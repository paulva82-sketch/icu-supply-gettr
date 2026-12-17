import gradio as gr
import os
import pandas as pd
from pydantic import BaseModel, Field
from typing import Literal
from tavily import TavilyClient
from google import genai
from google.genai import types

# Initialize clients (reads GEMINI_API_KEY and TAVILY_API_KEY from Render Environment Variables)
tavily = TavilyClient()
client = genai.Client()

# --- 1. Pydantic Schemas for Strict Live Verification ---
class VerifiedProduct(BaseModel):
    supplier: str = Field(description="Vendor or medical supply store name")
    item_name: str = Field(description="Exact product title and pack/case quantity if listed")
    unit_price: str = Field(description="Listed price and unit/pack size (e.g., '$14.50 / box of 100')")
    stock_status: Literal[
        "Verified In Stock",
        "Backordered / Delayed",
        "Account / Login Required",
        "Out of Stock",
        "Unverified"
    ] = Field(
        description=(
            "ONLY mark 'Verified In Stock' if the live page text explicitly shows an active "
            "'Add to Cart' or 'Buy Now' option with no backorder, pre-order, drop-ship delay, "
            "or 'Login/Account required to purchase' restriction."
        )
    )
    checkout_caveats: str = Field(
        description="Note hidden hurdles like minimum order quantities, 'ships in 2-4 weeks', or restricted medical license/account gates. Write 'None' if clear."
    )
    url: str = Field(description="Direct product URL")

class SearchResults(BaseModel):
    items: list[VerifiedProduct]

# --- 2. Search & Live Checkout Verification Logic ---
def run_search(query_text: str, history_dict: dict):
    query_text = (query_text or "").strip()
    if not query_text:
        return pd.DataFrame(), history_dict, gr.update()

    # Pull live page content (not just cached search snippets)
    search_resp = tavily.search(
        query=f"{query_text} price buy online",
        search_depth="advanced",
        include_raw_content=True,
        max_results=6
    )

    pages_payload = []
    for r in search_resp.get("results", []):
        live_text = (r.get("raw_content") or r.get("content") or "")[:4500]
        pages_payload.append(f"URL: {r['url']}\nPAGE TEXT:\n{live_text}\n---")

    if not pages_payload:
        return pd.DataFrame([{"Status": "No search results returned."}]), history_dict, gr.update()

    prompt = (
        f"Extract pricing and TRUE checkout availability for: {query_text}.\n"
        "Be skeptical: many medical suppliers display 'In Stock' at the top of a page even when "
        "the item is backordered, requires a facility login to add to cart, or has a multi-week lead time. "
        "Inspect the button labels and fine print in the PAGE TEXT carefully.\n\n"
        + "\n".join(pages_payload)
    )

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=SearchResults,
            temperature=0.0,
        ),
    )

    parsed = SearchResults.model_validate_json(response.text)

    # Filter strictly for items with a live, unrestricted Add-to-Cart path
    verified_only = [
        item.model_dump() for item in parsed.items
        if item.stock_status == "Verified In Stock"
    ]

    if not verified_only:
        df = pd.DataFrame([{
            "Supplier": "None Verified",
            "Item": query_text,
            "Price": "-",
            "Status": "No unrestricted 'Add to Cart' listings found",
            "Caveats": "Results were out of stock, backordered, or required a facility login",
            "Link": "-"
        }])
    else:
        df = pd.DataFrame(verified_only)
        df["Link"] = df.apply(
            lambda row: f'<a href="{row["url"]}" target="_blank" rel="noopener noreferrer">Buy at {row["supplier"]}</a>',
            axis=1
        )
        df = df.drop(columns=["url"])
        df = df.rename(columns={
            "supplier": "Supplier",
            "item_name": "Item",
            "unit_price": "Price",
            "stock_status": "Status",
            "checkout_caveats": "Caveats"
        })

    # Save search results in browser localStorage via BrowserState
    try:
        history_dict = dict(history_dict or {})
        label = query_text[:45] + ("..." if len(query_text) > 45 else "")
        history_dict[label] = df.to_dict(orient="records")
    except:
        pass
    
    # Keep the 15 most recent searches
    while len(history_dict) > 15:
        oldest_key = next(iter(history_dict))
        del history_dict[oldest_key]

    choices = list(reversed(history_dict.keys()))
    return df, history_dict, gr.update(choices=choices, value=label)

def load_from_history(selected_label: str, history_dict: dict):
    if not selected_label or not history_dict or selected_label not in history_dict:
        return gr.update(), gr.update()
    restored_df = pd.DataFrame(history_dict[selected_label])
    return selected_label, restored_df

def sync_dropdown_on_load(history_dict: dict):
    if not history_dict:
        return gr.update(choices=[])
    choices = list(reversed(history_dict.keys()))
    return gr.update(choices=choices)

# --- 3. Gradio UI Layout ---
with gr.Blocks(title="ICU Supply Price Finder") as demo:
    search_history = gr.BrowserState(default_value={})

    gr.Markdown("# ICU Supply Price Finder")
    gr.Markdown("Search medical supplies with live checkout verification and direct supplier links.")

    with gr.Row():
        history_dropdown = gr.Dropdown(
            label="Recent Searches (Saved in Browser)",
            choices=[],
            interactive=True
        )

    with gr.Row():
        with gr.Column(scale=4):
            query_input = gr.Textbox(
                label="Supply Name or SKU",
                placeholder="e.g., PDI Super Sani-Cloth Wipes or Sodium Chloride 0.9% 1000mL"
            )
        with gr.Column(scale=1):
            search_btn = gr.Button("Search Verified Prices", variant="primary")

    results_table = gr.Dataframe(
        label="Verified Live Results",
        datatype=["str", "str", "str", "str", "str", "markdown"],
        interactive=False
    )

    search_btn.click(
        fn=run_search,
        inputs=[query_input, search_history],
        outputs=[results_table, search_history, history_dropdown]
    )

    query_input.submit(
        fn=run_search,
        inputs=[query_input, search_history],
        outputs=[results_table, search_history, history_dropdown]
    )

    history_dropdown.change(
        fn=load_from_history,
        inputs=[history_dropdown, search_history],
        outputs=[query_input, results_table]
    )

    demo.load(
        fn=sync_dropdown_on_load,
        inputs=[search_history],
        outputs=[history_dropdown]
    )

if __name__ == "__main__":
        demo.launch(
        server_name="0.0.0.0",
        server_port=int(os.environ.get("PORT", 7860))
        )
    


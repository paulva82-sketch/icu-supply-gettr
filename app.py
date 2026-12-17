import os
from datetime import datetime
from typing import List
import gradio as gr
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from tavily import TavilyClient

# ==============================================================================
# 1. CONFIGURATION & API CLIENTS
# ==============================================================================
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY")

# Ensure you have both keys set in Render's Environment Variables tab
genai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
tavily_client = TavilyClient(api_key=TAVILY_API_KEY) if TAVILY_API_KEY else None

# Model choice - adjust if your account uses a different Flash identifier
GEMINI_MODEL = "gemini-3.5-flash-lite"


# ==============================================================================
# 2. STRUCTURED OUTPUT SCHEMA & VERIFICATION PIPELINE
# ==============================================================================
class VerifiedListing(BaseModel):
    supplier_name: str = Field(description="Vendor or store name")
    product_title: str = Field(description="Exact product name and pack/size")
    price: str = Field(description="Price per unit or case as listed, or 'Not listed'")
    stock_status: str = Field(
        description="Must be exactly one of: 'In Stock', 'Verify / Gate', 'Out of Stock'"
    )
    caveats: str = Field(
        description="Notes on login/GPO requirements, backorders, minimum qty, or 'None'"
    )
    url: str = Field(description="Direct link to the product page")


class SupplyVerificationReport(BaseModel):
    item_summary: str = Field(description="1-sentence summary of the best verified option found")
    listings: List[VerifiedListing] = Field(description="Top verified supplier listings found")


def search_and_verify_supply(query: str, max_results: int = 5) -> tuple[str, list[dict]]:
    """
    Runs a Tavily search with content extraction, passes the raw context to Gemini
    for structured stock/price verification, and returns (markdown_report, plain_dicts).
    """
    if not genai_client or not tavily_client:
        return (
            "⚠️ **Missing API Keys:** Please confirm `GEMINI_API_KEY` and `TAVILY_API_KEY` "
            "are set in your Render Environment Variables.",
            [],
        )

    cleaned_query = query.strip()
    if not cleaned_query:
        return "Please enter a medical supply name or SKU to search.", []

    try:
        # Step A: Live search + page content extraction via Tavily
        search_response = tavily_client.search(
            query=f"{cleaned_query} medical supply buy price in stock",
            search_depth="advanced",
            include_raw_content=True,
            max_results=max_results,
        )
        raw_results = search_response.get("results", [])

        if not raw_results:
            return f"No live listings found for **{cleaned_query}**.", []

        # Trim raw content per page so we stay well within prompt limits
        context_blocks = []
        for idx, r in enumerate(raw_results, start=1):
            snippet = (r.get("raw_content") or r.get("content") or "")[:3000]
            context_blocks.append(
                f"### Result {idx}\n"
                f"Title: {r.get('title', 'N/A')}\n"
                f"URL: {r.get('url', 'N/A')}\n"
                f"Content:\n{snippet}\n"
            )
        combined_context = "\n---\n".join(context_blocks)

        # Step B: Verify stock, price, and login/GPO caveats using Gemini
        prompt = (
            f"You are verifying online medical supply listings for an ICU nurse manager.\n"
            f"Target Supply: {cleaned_query}\n\n"
            f"Inspect the live page contents below. For each listing:\n"
            f"- Set stock_status to 'In Stock' ONLY if the page explicitly indicates availability/add-to-cart.\n"
            f"- Set stock_status to 'Verify / Gate' if pricing/stock requires login, a GPO/distributor account, "
            f"or is unclear from the snippet.\n"
            f"- Set stock_status to 'Out of Stock' if backordered or unavailable.\n"
            f"- Note any pack size differences, minimum order quantities, or shipping/account caveats.\n\n"
            f"Live Search Context:\n{combined_context}"
        )

        response = genai_client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=SupplyVerificationReport,
                temperature=0.1,
            ),
        )

        report = SupplyVerificationReport.model_validate_json(response.text)

        # Step C: Build clean Markdown output with badges & clickable links
        status_badges = {
            "In Stock": "✅ **In Stock**",
            "Verify / Gate": "⚠️ **Verify / Gate**",
            "Out of Stock": "❌ **Out of Stock**",
        }

        md_lines = [
            f"### Results for: *{cleaned_query}*",
            f"> {report.item_summary}",
            "",
            "| Status | Supplier & Product | Price | Caveats | Link |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]

        plain_records = []
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

        for item in report.listings:
            badge = status_badges.get(item.stock_status, "⚠️ **Verify**")
            safe_product = item.product_title.replace("|", "-")
            safe_caveats = item.caveats.replace("|", "-")
            link_md = f"[View Supplier]({item.url})" if item.url else "N/A"

            md_lines.append(
                f"| {badge} | **{item.supplier_name}**<br>{safe_product} | "
                f"{item.price} | {safe_caveats} | {link_md} |"
            )

            # Plain JSON-serializable dict for BrowserState
            plain_records.append(
                {
                    "timestamp": timestamp,
                    "query": cleaned_query,
                    "status": item.stock_status,
                    "supplier": item.supplier_name,
                    "product": item.product_title,
                    "price": item.price,
                    "caveats": item.caveats,
                    "url": item.url,
                }
            )

        return "\n".join(md_lines), plain_records

    except Exception as e:
        return f"❌ **Error during live verification:** `{str(e)}`", []


# ==============================================================================
# 3. BROWSERSTATE HISTORY HELPERS
# ==============================================================================
def render_history_markdown(history_list: list) -> str:
    """Formats the saved BrowserState list into a readable Markdown table."""
    if not history_list:
        return "*No saved searches yet. Run a live search and results will stay saved here.*"

    status_badges = {
        "In Stock": "✅ In Stock",
        "Verify / Gate": "⚠️ Verify / Gate",
        "Out of Stock": "❌ Out of Stock",
    }

    lines = [
        "| Time | Search Term | Status | Supplier & Item | Price | Link |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    # Show most recent first
    for entry in reversed(history_list):
        badge = status_badges.get(entry.get("status", ""), "⚠️ Verify")
        url = entry.get("url", "")
        link_md = f"[Open]({url})" if url else "N/A"
        lines.append(
            f"| {entry.get('timestamp', '')} | {entry.get('query', '')} | {badge} | "
            f"**{entry.get('supplier', '')}** — {entry.get('product', '')} | "
            f"{entry.get('price', 'N/A')} | {link_md} |"
        )
    return "\n".join(lines)


def handle_search(query: str, max_results: int, current_history: list):
    """Callback that runs live verification and appends plain dicts to BrowserState."""
    history = list(current_history) if isinstance(current_history, list) else []
    md_output, new_records = search_and_verify_supply(query, int(max_results))

    if new_records:
        # Keep the last 50 saved listing rows so browser storage stays snappy
        history.extend(new_records)
        history = history[-50:]

    return md_output, history, render_history_markdown(history)


def clear_history():
    """Clears BrowserState and updates the history display."""
    return [], render_history_markdown([])


# ==============================================================================
# 4. GRADIO UI, THEME & RENDER LAUNCH
# ==============================================================================
theme = gr.themes.Soft(
    primary_hue="teal",
    secondary_hue="slate",
    neutral_hue="slate",
)

custom_css = """
.gradio-container { max-width: 980px !important; margin: auto; }
.header-box { text-align: center; padding: 14px 0 6px 0; }
"""

with gr.Blocks(theme=theme, css=custom_css, title="ICU Supply Price Finder") as demo:
    # Browser-persisted state (survives refreshes on the same device/browser)
    history_state = gr.BrowserState(default_value=[])

    with gr.Column(elem_classes="header-box"):
        gr.Markdown(
            "# 🏥 ICU Supply Price Finder\n"
            "*Live stock verification, unit price lookup & persistent browser history*"
        )

    with gr.Tabs():
        # --- Tab 1: Live Search ---
        with gr.Tab("Live Search"):
            with gr.Row():
                query_input = gr.Textbox(
                    label="Supply Name or SKU",
                    placeholder="e.g., PDI Super Sani-Cloth Wipes or Sodium Chloride 0.9% IV bags",
                    scale=4,
                )
                max_results_input = gr.Slider(
                    minimum=2,
                    maximum=8,
                    value=5,
                    step=1,
                    label="Sources to Check",
                    scale=1,
                )

            search_btn = gr.Button("🔍 Search & Verify Stock", variant="primary")
            results_md = gr.Markdown(
                "*Enter a supply above to run a live stock and pricing check.*"
            )

        # --- Tab 2: Saved History ---
        with gr.Tab("Search History"):
            gr.Markdown(
                "Saved automatically in this browser session so results remain available after refreshing."
            )
            clear_btn = gr.Button("🗑️ Clear History", variant="secondary", size="sm")
            history_md = gr.Markdown()

    # Wire up interactions
    search_btn.click(
        fn=handle_search,
        inputs=[query_input, max_results_input, history_state],
        outputs=[results_md, history_state, history_md],
    )
    query_input.submit(
        fn=handle_search,
        inputs=[query_input, max_results_input, history_state],
        outputs=[results_md, history_state, history_md],
    )
    clear_btn.click(
        fn=clear_history,
        inputs=[],
        outputs=[history_state, history_md],
    )

    # Render saved BrowserState immediately when the page loads/refreshes
    demo.load(
        fn=render_history_markdown,
        inputs=[history_state],
        outputs=[history_md],
    )

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    demo.launch(server_name="0.0.0.0", server_port=port)

import os
import traceback
import pandas as pd
import gradio as gr
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from tavily import TavilyClient


class SupplyListing(BaseModel):
    vendor: str = Field(description="Supplier or distributor name")
    product_name: str = Field(description="Exact product title and SKU/NDC if found")
    pack_size: str = Field(description="Quantity per case/box")
    total_price: float | None = Field(description="Listed price in USD, or None if login required")
    unit_price_estimate: str = Field(description="Calculated price per single unit")
    in_stock: str = Field(description="In stock, backordered, or unknown")
    url: str = Field(description="Direct link to listing")


class SupplySearchReport(BaseModel):
    item_searched: str
    listings: list[SupplyListing]
    procurement_notes: str = Field(description="Notes on Rx requirements, backorders, or bulk savings")


def search_batch(items_text: str):
    try:
        gemini_key = os.environ.get("GEMINI_API_KEY", "").strip().splitlines()[0].strip()
        tavily_key = os.environ.get("TAVILY_API_KEY", "").strip().splitlines()[0].strip()

        if not gemini_key or not tavily_key:
            return pd.DataFrame(), "Missing GEMINI_API_KEY or TAVILY_API_KEY in Render Environment Variables.", None

        client = genai.Client(api_key=gemini_key)
        tavily = TavilyClient(api_key=tavily_key)

        items = [line.strip() for line in items_text.splitlines() if line.strip()]
        if not items:
            return pd.DataFrame(), "Enter at least one supply item.", None

        rows = []
        notes_list = []

        for query in items:
            search_results = tavily.search(
                query=f"{query} medical supply bulk case price in stock",
                search_depth="advanced",
                max_results=8,
                include_raw_content=False,
            )
            prompt = (
                f"Analyze these search results for '{query}'. Extract all valid vendor listings, "
                f"normalize pack sizes to calculate an estimated unit price, and sort from lowest "
                f"unit price to highest. Ignore blogs. Results: {search_results['results']}"
            )
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=SupplySearchReport,
                    temperature=0.1,
                ),
            )
            report = SupplySearchReport.model_validate_json(response.text)
            notes_list.append(f"**{query}**: {report.procurement_notes}")
            for listing in report.listings:
                rows.append({
                    "Searched Item": query,
                    "Vendor": listing.vendor,
                    "Product": listing.product_name,
                    "Pack Size": listing.pack_size,
                    "Total Price": f"${listing.total_price:.2f}" if listing.total_price else "Login Required",
                    "Unit Price": listing.unit_price_estimate,
                    "Status": listing.in_stock,
                    "Link": listing.url,
                })

        df = pd.DataFrame(rows)
        csv_path = "medical_supply_quotes.csv"
        df.to_csv(csv_path, index=False)
        return df, "\n\n".join(notes_list), csv_path

    except Exception:
        return pd.DataFrame(), f"### Error Details:\n```\n{traceback.format_exc()}\n```", None


with gr.Blocks(title="ICU Supply Price Finder") as demo:
    gr.Markdown("## ICU Procurement & Supply Price Finder\nPaste low-stock items below (one per line) to compare unit prices and export a CSV.")
    inp = gr.Textbox(
        lines=4,
        label="Supply Items (one per line)",
        value="PDI Super Sani-Cloth Germicidal Wipes canister\nSodium Chloride 0.9% 1000mL IV bag",
    )
    btn = gr.Button("Find Cheapest Prices", variant="primary")
    out_file = gr.File(label="Download CSV Spreadsheet")
    out_table = gr.DataFrame(label="Price Comparison")
    out_notes = gr.Markdown()
    btn.click(search_batch, inputs=inp, outputs=[out_table, out_notes, out_file])


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    demo.launch(server_name="0.0.0.0", server_port=port)
  

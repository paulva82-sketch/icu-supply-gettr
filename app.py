import os
import tempfile
from typing import List, Literal, Optional
import pandas as pd
import gradio as gr
from pydantic import BaseModel, Field
from tavily import TavilyClient
from google import genai
from google.genai import types

# Initialize API clients from Render environment variables
gemini_client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
tavily_client = TavilyClient(api_key=os.environ.get("TAVILY_API_KEY"))


class QuoteItem(BaseModel):
    item_searched: str = Field(description="Original medical supply item name")
    vendor: str = Field(description="Supplier or retailer name")
    product_title: str = Field(description="Exact product title from listing")
    stock_status: Literal["In Stock", "Low Stock", "Backordered", "Out of Stock", "Check Site"] = Field(
        description="Inventory availability status extracted from the listing snippet"
    )
    availability_note: str = Field(
        description="Shipping speed, lead time, or stock detail (e.g. 'Ships in 24 hrs', 'Out of stock online', or 'Not stated')"
    )
    package_price: Optional[float] = Field(
        default=None, description="Total listed package price in USD as a number, or null if not listed"
    )
    units_per_package: Optional[int] = Field(
        default=None, description="Number of individual units/count in package, or 1 if sold individually"
    )
    unit_price: Optional[float] = Field(
        default=None, description="Calculated price per individual unit in USD, or null if price unknown"
    )
    url: str = Field(description="Direct URL to the product page")


class QuoteExtraction(BaseModel):
    quotes: List[QuoteItem]


def search_and_extract(items_text: str, in_stock_only: bool):
    items = [line.strip() for line in items_text.splitlines() if line.strip()]
    if not items:
        empty_df = pd.DataFrame(
            columns=[
                "Item",
                "Vendor",
                "Stock Status",
                "Availability Note",
                "Package Price ($)",
                "Units",
                "Unit Price ($)",
                "Product Title",
                "URL",
            ]
        )
        return empty_df, None

    all_rows = []

    for item in items:
        query = f'"{item}" medical supply price ("in stock" OR "add to cart" OR "availability" OR "out of stock")'
        try:
            search_res = tavily_client.search(
                query=query,
                search_depth="advanced",
                max_results=6,
            )
            results = search_res.get("results", [])
        except Exception as e:
            all_rows.append(
                {
                    "Item": item,
                    "Vendor": "Search Error",
                    "Stock Status": "Check Site",
                    "Availability Note": str(e),
                    "Package Price ($)": None,
                    "Units": None,
                    "Unit Price ($)": None,
                    "Product Title": "",
                    "URL": "",
                }
            )
            continue

        if not results:
            continue

        snippets_blob = "\n\n".join(
            f"Title: {r.get('title', '')}\nURL: {r.get('url', '')}\nSnippet: {r.get('content', '')}"
            for r in results
        )

        prompt = (
            f"Extract vendor pricing and live inventory availability for the medical supply item: '{item}'.\n"
            "Rules:\n"
            "1. Only include results that are actual product or supplier pages.\n"
            "2. Determine stock_status strictly from the snippet text:\n"
            "   - 'In Stock' if it says in stock, available, ready to ship, ships today/tomorrow, or add to cart.\n"
            "   - 'Low Stock' if it says limited stock, few left, or low inventory.\n"
            "   - 'Backordered' if it says backordered, pre-order, or ships in X weeks.\n"
            "   - 'Out of Stock' if it says out of stock, sold out, currently unavailable, or discontinued.\n"
            "   - 'Check Site' if inventory status is not mentioned in the snippet.\n"
            "3. Calculate unit_price = round(package_price / units_per_package, 4) when both are known.\n\n"
            f"Search Results:\n{snippets_blob}"
        )

        try:
            response = gemini_client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=QuoteExtraction,
                    temperature=0.1,
                ),
            )
            parsed = QuoteExtraction.model_validate_json(response.text)

            for q in parsed.quotes:
                if in_stock_only and q.stock_status in ("Out of Stock", "Backordered"):
                    continue

                unit_val = q.unit_price
                if unit_val is None and q.package_price is not None and q.units_per_package:
                    unit_val = round(q.package_price / q.units_per_package, 4)

                all_rows.append(
                    {
                        "Item": item,
                        "Vendor": q.vendor,
                        "Stock Status": q.stock_status,
                        "Availability Note": q.availability_note,
                        "Package Price ($)": q.package_price,
                        "Units": q.units_per_package,
                        "Unit Price ($)": unit_val,
                

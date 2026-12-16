import gradio as gr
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
    if not query

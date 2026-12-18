import gradio as gr
import html
import os
from google import genai
from google.genai import types
#Initialize Gemini Client
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
def render_mobile_cards(results):
if not results:
return "<p style='color:#666; padding:12px;'>No results found yet.</p>"
cards_html = []
for item in results:
title = html.escape(str(item.get('title', 'Unknown Item')))
supplier = html.escape(str(item.get('supplier', 'Supplier')))
price = html.escape(str(item.get('price', 'N/A')))
status = html.escape(str(item.get('status', 'Verify')))
url = html.escape(str(item.get('url', '#')))
note = html.escape(str(item.get('note', '')))
status_lower = status.lower()
if 'in stock' in status_lower:
badge_bg, badge_fg = '#dcfce7', '#166534'
elif 'out' in status_lower or 'backorder' in status_lower:
badge_bg, badge_fg = '#fee2e2', '#991b1b'
else:
badge_bg, badge_fg = '#fef9c3', '#854d0e'
note_block = (
f"<div style='font-size:13px; color:#555; margin-top:6px;'>{note}</div>"
if note else ''
)
card = f"""
<div style="
border: 1px solid #d1d5db;
border-radius: 12px;
padding: 14px;
margin-bottom: 12px;
background: #ffffff;
box-shadow: 0 1px 2px rgba(0,0,0,0.05);
font-family: system-ui, -apple-system, sans-serif;
">
<div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
<div style="font-weight:700; font-size:15px; color:#111827; line-height:1.3;">
{title}
</div>
<div style="font-weight:700; font-size:16px; color:#0f766e; white-space:nowrap;">
{price}
</div>
</div>
<div style="display:flex; align-items:center; gap:8px; margin-top:8px; flex-wrap:wrap;">
<span style="font-size:13px; color:#374151; font-weight:500;">{supplier}</span>
<span style="
font-size:12px;
font-weight:600;
background:{badge_bg};
color:{badge_fg};
padding:3px 8px;
border-radius:999px;
">{status}</span>
</div>
{note_block}
<a href="{url}" target="_blank" rel="noopener noreferrer" style="
display:block;
text-align:center;
margin-top:12px;
padding:10px 12px;
background:#0f766e;
color:#ffffff;
text-decoration:none;
border-radius:8px;
font-weight:600;
font-size:14px;
">Open Listing / Verify Stock</a>
</div>
"""
cards_html.append(card)
return ''.join(cards_html)
def search_suppliers(query, history):
if not query.strip():
return "", history
updated_history = history + f"\nUser asked about: {query}"
try:
response = client.models.generate_content(
model='gemini-2.5-flash',
contents=query,
config=types.GenerateContentConfig(
temperature=0.2,
system_instruction=(
"You are a medical supply price and stock finder. "
"For the user query, provide a list of relevant suppliers, real-time or estimated pricing, "
"and stock status. Format each item as a JSON object with keys: title, supplier, price, "
"status (e.g., In Stock, Out of Stock, Call for Availability), url, and note."
),
),
)
results = response.text
except Exception as e:
results = f"Error performing search: {str(e)}"
return results, updated_history
def launch_ui():
with gr.Blocks(theme=gr.themes.Soft()) as demo:
gr.Markdown("# ICU Supply Price Finder")
history_state = gr.State("")
with gr.Row():
search_input = gr.Textbox(
label="Enter Medical Supply Item",
placeholder="e.g., Puritan Bennett 980 ventilator circuit",
scale=4
)
search_button = gr.Button("Search", variant="primary", scale=1)
results_output = gr.HTML(label="Results")
search_button.click(
fn=search_suppliers,
inputs=[search_input, history_state],
outputs=[results_output, history_state]
)
demo.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", "7860")))
if name == "main":
launch_ui()

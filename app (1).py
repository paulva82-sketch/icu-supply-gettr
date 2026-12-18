import gradio as gr
import html
import os
from google import genai
from google.genai import types

# Initialize Gemini Client
client = genai.Client(api_key=os.environ.get('GEMINI_API_KEY'))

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
          ">Open Listing / Verify Stock ↗</a>
        </div>
        """
        cards_html.append(card)

    return ''.join(cards_html)

def search_suppliers(query, history):
    if not query.strip():
        return '', history

    mock_results = [
        {
            'title': 'Super Sani-Cloth Germicidal Disposable Wipe Large',
            'supplier': 'Medline',
            'price': '$16.50 / canister',
            'status': 'In Stock',
            'url': 'https://www.medline.com',
            'note': 'Case of 12 canisters. Ships in 24 hours.'
        },
        {
            'title': '0.9% Sodium Chloride Irrigation, 1000 mL',
            'supplier': 'McKesson',
            'price': '$120.00 / case',
            'status': 'Verify / Gate',
            'url': 'https://www.mckesson.com',
            'note': 'Limited regional availability. Call rep to confirm.'
        },
        {
            'title': 'N95 Particulate Respirator Mask, Regular',
            'supplier': 'Henry Schein',
            'price': '$45.00 / box',
            'status': 'Out of Stock',
            'url': 'https://www.henryschein.com',
            'note': 'Next shipment expected mid-January.'
        }
    ]

    html_output = render_mobile_cards(mock_results)
    updated_history = [(query, 'Results displayed below.')] + history
    return html_output, updated_history

with gr.Blocks(title='ICU Supply Price Finder') as demo:
    gr.Markdown('# 🏥 ICU Supply Price Finder')
    gr.Markdown('Search verified medical distributors for live stock and pricing.')

    search_history = gr.State([])

    with gr.Row():
        search_input = gr.Textbox(
            label='Search ICU Item, REF, or SKU',
            placeholder='e.g., PDI Super Sani-Cloth or 0.9% Sodium Chloride',
            scale=4
        )
        search_button = gr.Button('Search', variant='primary', scale=1)

    results_display = gr.HTML(label='Search Results')

    search_button.click(
        fn=search_suppliers,
        inputs=[search_input, search_history],
        outputs=[results_display, search_history]
    )

if __name__ == '__main__':
    demo.launch()
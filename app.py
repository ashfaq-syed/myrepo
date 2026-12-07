import json, os, re, sqlite3
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, flash, g, jsonify, redirect, render_template_string, request, session, url_for
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from werkzeug.security import check_password_hash, generate_password_hash

GEMINI_MODEL = "gemini-2.5-flash"
DB_PATH = "marketmate.db"

class ContentOut(BaseModel):
    instagram_caption: str
    facebook_post: str
    ad_copy: str
    product_description: str
    hashtags: list[str]
    whatsapp_promo: str
    cta_suggestions: list[str]

class CampaignKPI(BaseModel):
    estimated_reach: str
    estimated_clicks: str
    estimated_conversions: str
    estimated_roas: str
    disclaimer: str = "AI Estimate - Not Guaranteed"

class CampaignOut(BaseModel):
    campaign_name: str
    objective: str
    target_audience: str
    content_strategy: str
    promotional_strategy: str
    budget_breakdown: str
    expected_kpis: CampaignKPI

class Persona(BaseModel):
    segment_name: str
    description: str
    demographics_interests: str
    pain_points_needs: str
    recommended_message: str
    best_platform: str

class SegmentsOut(BaseModel):
    segments: list[Persona]

class OfferItem(BaseModel):
    offer_type: str
    headline: str
    offer_details: str
    discount_value: str
    margin_protection_note: str
    why_it_works: str
    validity_suggestion: str

class OffersOut(BaseModel):
    offers: list[OfferItem]

class AuditOut(BaseModel):
    performance_summary: str
    weaknesses: list[str]
    content_improvements: list[str]
    audience_improvements: list[str]
    promo_improvements: list[str]
    next_actions: list[str]

def ask_gemini_json(prompt, schema, sys_inst):
    key = os.getenv("GEMINI_API_KEY", "")
    if not key:
        raise ValueError("GEMINI_API_KEY missing in terminal!")
    client = genai.Client(api_key=key)
    res = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(system_instruction=sys_inst, response_mime_type="application/json", response_schema=schema, temperature=0.7)
    )
    return schema.model_validate_json(res.text).model_dump()

def init_db():
    c = sqlite3.connect(DB_PATH)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, full_name TEXT, email TEXT UNIQUE, password_hash TEXT);
    CREATE TABLE IF NOT EXISTS business_profiles (id INTEGER PRIMARY KEY, user_id INTEGER UNIQUE, business_name TEXT, category TEXT, description TEXT, location TEXT, target_audience TEXT, marketing_goals TEXT);
    CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, user_id INTEGER, name TEXT, description TEXT, price REAL, cost_price REAL);
    CREATE TABLE IF NOT EXISTS campaigns (id INTEGER PRIMARY KEY, user_id INTEGER, campaign_name TEXT, objective TEXT, platform TEXT, duration_days INTEGER, content_strategy TEXT, promotional_strategy TEXT, suggested_budget REAL, expected_kpis_json TEXT);
    CREATE TABLE IF NOT EXISTS campaign_metrics (id INTEGER PRIMARY KEY, user_id INTEGER, impressions INTEGER, clicks INTEGER, engagement INTEGER, conversions INTEGER, spend REAL, revenue_generated REAL, is_demo_data INTEGER DEFAULT 0, recorded_date TEXT);
    CREATE TABLE IF NOT EXISTS chat_history (id INTEGER PRIMARY KEY, user_id INTEGER, role TEXT, message TEXT);
    """)
    c.commit(); c.close()

init_db()
app = Flask(__name__)
app.secret_key = "marketmate-2026"

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db: db.close()

@app.before_request
def load_user():
    uid = session.get("user_id")
    g.user = get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone() if uid else None

def seed_demo(db, uid):
    db.execute("INSERT OR REPLACE INTO business_profiles (user_id, business_name, category, description, location, target_audience, marketing_goals) VALUES (?,?,?,?,?,?,?)",
               (uid, "Spice & Crust Artisanal Cafe", "Cafe / Restaurant", "Wood-fired sourdough pizzas & specialty filter coffee", "Indiranagar, Bengaluru", "Tech professionals & students", "Boost weekday footfall & WhatsApp repeat orders"))
    if db.execute("SELECT COUNT(*) c FROM products WHERE user_id=?", (uid,)).fetchone()["c"] == 0:
        db.executemany("INSERT INTO products (user_id, name, description, price, cost_price) VALUES (?,?,?,?,?)", [
            (uid, "Tandoori Paneer Sourdough Pizza", "Smoky tandoori paneer on 48h sourdough", 449, 145),
            (uid, "Filter Kaapi Tiramisu Jar", "Chikmagalur filter coffee mascarpone dessert", 249, 75),
            (uid, "Work-From-Cafe Day Pass", "Unlimited cold brew + toastie + Wi-Fi", 399, 110)
        ])
    if db.execute("SELECT COUNT(*) c FROM campaign_metrics WHERE user_id=?", (uid,)).fetchone()["c"] == 0:
        db.execute("INSERT INTO campaign_metrics (user_id, impressions, clicks, engagement, conversions, spend, revenue_generated, is_demo_data, recorded_date) VALUES (?, 19400, 410, 1280, 46, 4200, 18354, 1, '2026-12-05')", (uid,))
    db.commit()

@app.route("/")
def home():
    return render_template_string("""
    <body style="font-family:sans-serif; background:#0B2522; color:white; display:grid; place-items:center; height:100vh; text-align:center;">
      <div>
        <h1 style="font-size:2.5rem;">MarketMate AI</h1>
        <p style="color:#A7F3D0; margin:1rem 0 2rem;">Personal AI Marketing & Growth OS for Small Businesses</p>
        <a href="/demo" style="background:#10B981; color:#0B2522; padding:14px 28px; border-radius:8px; text-decoration:none; font-weight:bold;">Launch Instant Judge Demo</a>
      </div>
    </body>""")

@app.route("/demo")
def demo():
    db = get_db()
    u = db.execute("SELECT * FROM users WHERE email='judge@marketmate.ai'").fetchone()
    uid = u["id"] if u else db.execute("INSERT INTO users (full_name, email, password_hash) VALUES ('Judge Demo', 'judge@marketmate.ai', 'demo')").lastrowid
    db.commit()
    seed_demo(db, uid)
    session["user_id"] = uid
    return redirect("/dashboard")

@app.route("/dashboard")
def dashboard():
    if not g.user: return redirect("/")
    db = get_db(); uid = g.user["id"]
    prof = db.execute("SELECT * FROM business_profiles WHERE user_id=?", (uid,)).fetchone()
    prods = db.execute("SELECT * FROM products WHERE user_id=?", (uid,)).fetchall()
    chats = db.execute("SELECT * FROM chat_history WHERE user_id=?", (uid,)).fetchall()
    return render_template_string("""
    <body style="font-family:sans-serif; margin:0; background:#F8FAFC; color:#0F172A;">
      <div style="background:#0B2522; color:white; padding:1rem 2rem; display:flex; justify-content:space-between; align-items:center;">
        <strong>MarketMate AI — {{ prof.business_name }} ({{ prof.location }})</strong>
        <span style="background:#133834; padding:4px 12px; border-radius:20px; color:#6EE7B7;">Gemini 2.5 Flash Active</span>
      </div>
      <div style="max-width:1100px; margin:2rem auto; padding:0 1rem; display:grid; grid-template-columns:1fr 1fr; gap:1.5rem;">
        <div style="background:white; padding:1.5rem; border-radius:12px; border:1px solid #E2E8F0;">
          <h2>1. AI Content Studio (7-Asset Pack)</h2>
          <select id="prod" style="width:100%; padding:10px; margin:8px 0;">
            {% for p in prods %}<option value="{{ p.name }} (Rs.{{ p.price }})">{{ p.name }} - Rs.{{ p.price }}</option>{% endfor %}
          </select>
          <select id="tone" style="width:100%; padding:10px; margin:8px 0;">
            <option>Hinglish Conversational</option><option>Friendly English</option><option>Urgent FOMO</option>
          </select>
          <button onclick="genContent()" id="cbtn" style="background:#059669; color:white; border:none; padding:12px 20px; border-radius:8px; cursor:pointer; font-weight:bold; width:100%;">Generate Instagram, WhatsApp & Ad Copy</button>
          <pre id="cout" style="background:#F1F5F9; padding:1rem; border-radius:8px; white-space:pre-wrap; margin-top:1rem; font-size:0.85rem;"></pre>
        </div>

        <div style="background:white; padding:1.5rem; border-radius:12px; border:1px solid #E2E8F0;">
          <h2>2. Smart Margin-Safe Offer Engine</h2>
          <p style="color:#475569; font-size:0.9rem;">Generates 6 profit-protected offers using your product cost & selling prices.</p>
          <button onclick="genOffers()" id="obtn" style="background:#0B2522; color:white; border:none; padding:12px 20px; border-radius:8px; cursor:pointer; font-weight:bold; width:100%;">Generate 6 Margin-Safe Offers</button>
          <pre id="oout" style="background:#F1F5F9; padding:1rem; border-radius:8px; white-space:pre-wrap; margin-top:1rem; font-size:0.85rem; max-height:300px; overflow:auto;"></pre>
        </div>

        <div style="background:white; padding:1.5rem; border-radius:12px; border:1px solid #E2E8F0; grid-column:span 2;">
          <h2>3. AI Marketing Doctor (Context-Aware Advisor)</h2>
          <div id="chatbox" style="background:#F8FAFC; border:1px solid #E2E8F0; padding:1rem; border-radius:8px; height:220px; overflow-y:auto; margin-bottom:1rem;">
            {% for m in chats %}<p><strong>{{ m.role.upper() }}:</strong> {{ m.message }}</p>{% endfor %}
          </div>
          <div style="display:flex; gap:0.5rem;">
            <input id="msg" placeholder="Ask: Build a 7-day WhatsApp & Instagram plan for my cafe..." style="flex:1; padding:10px; border:1px solid #CBD5E1; border-radius:8px;" />
            <button onclick="sendChat()" id="sbtn" style="background:#059669; color:white; border:none; padding:10px 24px; border-radius:8px; font-weight:bold; cursor:pointer;">Ask AI Doctor</button>
          </div>
        </div>
      </div>
      <script>
      async function genContent() {
        const btn = document.getElementById('cbtn'); btn.disabled = true; btn.innerText = 'Generating with Gemini...';
        const r = await fetch('/api/content', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({product:document.getElementById('prod').value, tone:document.getElementById('tone').value})});
        const d = await r.json();
        document.getElementById('cout').innerText = d.error ? d.error : `INSTAGRAM:\n${d.instagram_caption}\n\nWHATSAPP:\n${d.whatsapp_promo}\n\nHASHTAGS:\n${d.hashtags.join(' ')}`;
        btn.disabled = false; btn.innerText = 'Generate Instagram, WhatsApp & Ad Copy';
      }
      async function genOffers() {
        const btn = document.getElementById('obtn'); btn.disabled = true; btn.innerText = 'Calculating margins...';
        const r = await fetch('/api/offers', {method:'POST'});
        const d = await r.json();
        document.getElementById('oout').innerText = d.error ? d.error : d.offers.map(o => `[${o.offer_type}] ${o.headline}\n${o.offer_details}\nMargin Math: ${o.margin_protection_note}`).join('\n\n---\n\n');
        btn.disabled = false; btn.innerText = 'Generate 6 Margin-Safe Offers';
      }
      async function sendChat() {
        const inp = document.getElementById('msg'), box = document.getElementById('chatbox'), m = inp.value;
        if(!m) return;
        box.innerHTML += `<p><strong>USER:</strong> ${m}</p>`; inp.value = '';
        const r = await fetch('/api/chat', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({message:m})});
        const d = await r.json();
        box.innerHTML += `<p style="color:#065F46;"><strong>AI DOCTOR:</strong> ${d.reply || d.error}</p>`;
        box.scrollTop = box.scrollHeight;
      }
      </script>
    </body>""", prof=prof, prods=prods, chats=chats)

@app.route("/api/content", methods=["POST"])
def api_content():
    d = request.json
    try:
        res = ask_gemini_json(f"Create marketing copy for {d['product']} in {d['tone']} tone for Spice & Crust Cafe Indiranagar Bengaluru.", ContentOut, "You are an Indian small business marketing expert.")
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/offers", methods=["POST"])
def api_offers():
    try:
        res = ask_gemini_json("Create 6 margin-safe offers for Spice & Crust Cafe (Pizza Rs.449 cost 145, Tiramisu Rs.249 cost 75, WFH Pass Rs.399 cost 110).", OffersOut, "You are a retail pricing strategist.")
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/chat", methods=["POST"])
def api_chat():
    m = request.json["message"]
    key = os.getenv("GEMINI_API_KEY", "")
    if not key: return jsonify({"error": "Set GEMINI_API_KEY in terminal first!"}), 500
    client = genai.Client(api_key=key)
    r = client.models.generate_content(model=GEMINI_MODEL, contents=f"You are AI Marketing Doctor for Spice & Crust Cafe Bengaluru (Pizza Rs.449, Tiramisu Rs.249, WFH Pass Rs.399, CTR 2.1%, ROAS 4.3x). User asks: {m}")
    db = get_db()
    db.execute("INSERT INTO chat_history (user_id, role, message) VALUES (?, 'user', ?)", (g.user["id"], m))
    db.execute("INSERT INTO chat_history (user_id, role, message) VALUES (?, 'assistant', ?)", (g.user["id"], r.text))
    db.commit()
    return jsonify({"reply": r.text})

if __name__ == "__main__":
    print("OPEN THIS LINK IN BROWSER: http://127.0.0.1:5000")
    app.run(host="0.0.0.0", port=5000, debug=True)

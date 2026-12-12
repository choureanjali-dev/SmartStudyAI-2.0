import os, sqlite3, hashlib, secrets, json, io
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Request, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from dotenv import load_dotenv
from pypdf import PdfReader
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

load_dotenv()
BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "smartstudy.db"
app = FastAPI(title="SmartStudyAI", version="1.0.0")
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SESSION_SECRET", "change-this-secret-before-deployment"))
app.mount("/static", StaticFiles(directory=BASE / "app" / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "app" / "templates")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL, plan TEXT DEFAULT 'free', stripe_customer_id TEXT);
        CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL);
        """)
init_db()

def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()
    return salt, digest

def current_user(request):
    uid = request.session.get("uid")
    if not uid: return None
    with db() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

def require_user(request):
    user = current_user(request)
    if not user: raise HTTPException(401, "Please sign in first.")
    return user

def gemini_reply(prompt, history=None, image_bytes=None, mime_type=None):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "AI is not configured yet. Add GEMINI_API_KEY in your environment settings.")
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=key)
        contents = []
        for m in (history or [])[-12:]:
            contents.append(types.Content(role="user" if m["role"] == "user" else "model",
                                          parts=[types.Part.from_text(text=m["content"])]))
        parts = [types.Part.from_text(text=prompt)]
        if image_bytes and mime_type:
            parts.append(types.Part.from_bytes(data=image_bytes, mime_type=mime_type))
        contents.append(types.Content(role="user", parts=parts))
        response = client.models.generate_content(model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"), contents=contents)
        return response.text or "I couldn't generate a response. Please try again."
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"AI request failed: {str(e)[:300]}")

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request, "user": current_user(request)})

@app.post("/api/register")
async def register(request: Request, email: str = Form(...), password: str = Form(...)):
    email = email.strip().lower()
    if len(password) < 8: raise HTTPException(400, "Password must be at least 8 characters.")
    salt, hashed = hash_password(password)
    try:
        with db() as c:
            cur = c.execute("INSERT INTO users(email,salt,password_hash) VALUES(?,?,?)", (email,salt,hashed))
            uid = cur.lastrowid
        request.session["uid"] = uid
        return {"ok": True}
    except sqlite3.IntegrityError:
        raise HTTPException(409, "An account with this email already exists.")

@app.post("/api/login")
async def login(request: Request, email: str = Form(...), password: str = Form(...)):
    with db() as c:
        user = c.execute("SELECT * FROM users WHERE email=?", (email.strip().lower(),)).fetchone()
    if not user: raise HTTPException(401, "Incorrect email or password.")
    _, hashed = hash_password(password, user["salt"])
    if not secrets.compare_digest(hashed, user["password_hash"]): raise HTTPException(401, "Incorrect email or password.")
    request.session["uid"] = user["id"]
    return {"ok": True}

@app.post("/api/logout")
async def logout(request: Request):
    request.session.clear()
    return {"ok": True}

@app.get("/api/me")
async def me(request: Request):
    u = current_user(request)
    return {"logged_in": bool(u), "email": u["email"] if u else None, "plan": u["plan"] if u else "guest"}

@app.get("/api/chats")
async def list_chats(request: Request):
    u = require_user(request)
    with db() as c:
        rows = c.execute("SELECT id,title,created_at FROM chats WHERE user_id=? ORDER BY id DESC", (u["id"],)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/chats")
async def create_chat(request: Request):
    u = require_user(request)
    title = "New chat"
    with db() as c:
        cur = c.execute("INSERT INTO chats(user_id,title,created_at) VALUES(?,?,?)", (u["id"],title,datetime.utcnow().isoformat()))
    return {"id": cur.lastrowid, "title": title}

@app.get("/api/chats/{chat_id}")
async def get_chat(chat_id: int, request: Request):
    u = require_user(request)
    with db() as c:
        chat = c.execute("SELECT * FROM chats WHERE id=? AND user_id=?", (chat_id,u["id"])).fetchone()
        if not chat: raise HTTPException(404,"Chat not found.")
        msgs = c.execute("SELECT role,content,created_at FROM messages WHERE chat_id=? ORDER BY id", (chat_id,)).fetchall()
    return {"chat": dict(chat), "messages": [dict(m) for m in msgs]}

@app.delete("/api/chats/{chat_id}")
async def delete_chat(chat_id: int, request: Request):
    u = require_user(request)
    with db() as c:
        c.execute("DELETE FROM messages WHERE chat_id=? AND chat_id IN (SELECT id FROM chats WHERE user_id=?)", (chat_id,u["id"]))
        c.execute("DELETE FROM chats WHERE id=? AND user_id=?", (chat_id,u["id"]))
    return {"ok": True}

@app.post("/api/chat")
async def chat(request: Request, chat_id: int = Form(...), message: str = Form(...), image: Optional[UploadFile] = File(None)):
    u = require_user(request)
    message = message.strip()
    if not message and not image: raise HTTPException(400,"Enter a message or attach an image.")
    with db() as c:
        chatrow = c.execute("SELECT * FROM chats WHERE id=? AND user_id=?", (chat_id,u["id"])).fetchone()
        if not chatrow: raise HTTPException(404,"Chat not found.")
        history = [dict(x) for x in c.execute("SELECT role,content FROM messages WHERE chat_id=? ORDER BY id", (chat_id,)).fetchall()]
    img_bytes, mime = None, None
    if image:
        if image.content_type not in ("image/png","image/jpeg","image/webp"): raise HTTPException(400,"Upload PNG, JPG or WEBP images.")
        img_bytes = await image.read()
        if len(img_bytes) > 8*1024*1024: raise HTTPException(400,"Image must be smaller than 8 MB.")
        mime = image.content_type
    with db() as c:
        c.execute("INSERT INTO messages(chat_id,role,content,created_at) VALUES(?,?,?,?)",(chat_id,"user",message or "[Image attached]",datetime.utcnow().isoformat()))
    answer = gemini_reply(message or "Describe this image and answer helpfully.", history, img_bytes, mime)
    with db() as c:
        c.execute("INSERT INTO messages(chat_id,role,content,created_at) VALUES(?,?,?,?)",(chat_id,"assistant",answer,datetime.utcnow().isoformat()))
        if chatrow["title"] == "New chat" and message:
            c.execute("UPDATE chats SET title=? WHERE id=?", (message[:42],chat_id))
    return {"answer": answer}

@app.post("/api/upload-pdf")
async def upload_pdf(request: Request, file: UploadFile = File(...)):
    require_user(request)
    if file.content_type != "application/pdf": raise HTTPException(400,"Please upload a PDF.")
    data = await file.read()
    if len(data) > 15*1024*1024: raise HTTPException(400,"PDF must be smaller than 15 MB.")
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((p.extract_text() or "") for p in reader.pages[:40])
    except Exception: raise HTTPException(400,"Could not read this PDF.")
    if not text.strip(): raise HTTPException(400,"No selectable text found in PDF.")
    request.session["pdf_context"] = text[:45000]
    request.session["pdf_name"] = file.filename
    return {"ok":True,"filename":file.filename,"characters":len(text)}

@app.post("/api/ask-pdf")
async def ask_pdf(request: Request, question: str = Form(...)):
    require_user(request)
    context = request.session.get("pdf_context")
    if not context: raise HTTPException(400,"Upload a PDF first.")
    answer = gemini_reply("Answer the question using the document context. If information is absent, say so.\n\nDOCUMENT:\n"+context+"\n\nQUESTION:\n"+question)
    return {"answer":answer}

@app.post("/api/generate-pdf")
async def generate_pdf(request: Request, title: str = Form(...), content: str = Form(...)):
    require_user(request)
    buf = io.BytesIO()
    p = canvas.Canvas(buf, pagesize=letter)
    width, height = letter
    y = height - 55
    p.setFont("Helvetica-Bold", 16); p.drawString(50,y,title[:100]); y -= 32
    p.setFont("Helvetica",10)
    for paragraph in content.splitlines():
        words = paragraph.split()
        line = ""
        for word in words:
            candidate = (line+" "+word).strip()
            if p.stringWidth(candidate,"Helvetica",10) > width-100:
                p.drawString(50,y,line); y -= 15; line = word
                if y < 55: p.showPage(); p.setFont("Helvetica",10); y=height-55
            else: line = candidate
        if line: p.drawString(50,y,line); y -= 17
        if y < 55: p.showPage(); p.setFont("Helvetica",10); y=height-55
    p.save(); buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf", headers={"Content-Disposition":'attachment; filename="SmartStudyAI-notes.pdf"'})

@app.post("/api/notes")
async def notes(request: Request, topic: str = Form(...), level: str = Form("Detailed")):
    require_user(request)
    result = gemini_reply(f"Create well-structured {level} study notes on: {topic}. Include headings, explanations, examples, key points and a concise summary.")
    return {"content":result}

@app.post("/api/quiz")
async def quiz(request: Request, topic: str = Form(...), count: int = Form(10)):
    require_user(request)
    result = gemini_reply(f"Create {max(3,min(count,20))} multiple-choice questions on {topic}. Give four options A-D and clearly mark the correct answer with a brief explanation.")
    return {"content":result}

@app.post("/api/diagram")
async def diagram(request: Request, topic: str = Form(...)):
    require_user(request)
    result = gemini_reply(f"Create a topic-specific Mermaid flowchart for: {topic}. Return ONLY valid Mermaid flowchart syntax starting with flowchart TD. Make it genuinely specific to the topic, not a generic input-processing-output diagram.")
    return {"mermaid":result}

@app.post("/api/billing/checkout")
async def checkout(request: Request, plan: str = Form("pro")):
    u = require_user(request)
    price = os.getenv("STRIPE_PRO_PRICE_ID") if plan == "pro" else os.getenv("STRIPE_PLUS_PRICE_ID")
    if not os.getenv("STRIPE_SECRET_KEY") or not price:
        raise HTTPException(503,"Subscriptions are not configured. Add Stripe secret key and price IDs in deployment settings.")
    try:
        import stripe
        stripe.api_key = os.getenv("STRIPE_SECRET_KEY")
        session = stripe.checkout.Session.create(
            mode="subscription", line_items=[{"price":price,"quantity":1}],
            success_url=os.getenv("APP_URL","http://localhost:8000")+"/?billing=success",
            cancel_url=os.getenv("APP_URL","http://localhost:8000")+"/?billing=cancel",
            customer_email=u["email"], metadata={"user_id":str(u["id"])}
        )
        return {"url":session.url}
    except Exception as e: raise HTTPException(502,f"Stripe checkout failed: {str(e)[:200]}")

@app.get("/health")
async def health():
    return {"status":"ok","app":"SmartStudyAI"}


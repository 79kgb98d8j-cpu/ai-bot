from flask import Flask, redirect, request, session, render_template, jsonify
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import os
import base64
import re
from email.mime.text import MIMEText
from backend import generate_ai_reply_local

app = Flask(__name__)
app.secret_key = "nandana-super-secret-key"

app.config.update(
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=False
)

CLIENT_SECRETS_FILE = "client_secret.json"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send"
]
REDIRECT_URI = "http://localhost:5000/oauth2callback"


@app.route("/")
def home_page():
    return render_template("index.html")


@app.route("/auth")
def auth():
    session.clear()
    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI
    )

    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent"
    )

    session["oauth_state"] = state
    return redirect(auth_url)


@app.route("/oauth2callback")
def oauth2callback():
    state = session.get("oauth_state")

    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        state=state,
        redirect_uri=REDIRECT_URI
    )

    flow.fetch_token(authorization_response=request.url)
    creds = flow.credentials

    with open("token.json", "w") as f:
        f.write(creds.to_json())

    return redirect("/ui_emails")


@app.route("/logout")
def logout():
    session.clear()
    if os.path.exists("token.json"):
        os.remove("token.json")
    return redirect("/")


def extract_email_body(payload):
    def decode_part(part):
        data = part.get("body", {}).get("data")
        if not data:
            return None

        text = base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
        if part.get("mimeType") == "text/html":
            text = re.sub(r"<[^>]+>", "", text)

        return text.strip()

    if "data" in payload.get("body", {}):
        return decode_part(payload)

    for part in payload.get("parts", []) or []:
        text = decode_part(part)
        if text:
            return text

    return ""


def build_reply_message(to_addr, from_addr, subject, in_reply_to, reply_text):
    mime = MIMEText(reply_text)
    mime["To"] = to_addr
    mime["From"] = from_addr

    if subject and not subject.lower().startswith("re:"):
        mime["Subject"] = "Re: " + subject
    else:
        mime["Subject"] = subject or "Re: "

    mime["In-Reply-To"] = in_reply_to
    mime["References"] = in_reply_to

    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode().rstrip("=")
    return {"raw": raw}


@app.route("/ui_emails")
def ui_emails():
    creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    service = build("gmail", "v1", credentials=creds)

    results = service.users().messages().list(
        userId="me",
        q="is:unread",
        maxResults=20
    ).execute()

    msgs = results.get("messages", [])
    email_list = []

    for m in msgs:
        msg = service.users().messages().get(
            userId="me", id=m["id"], format="full"
        ).execute()

        headers = {h["name"].lower(): h["value"] for h in msg["payload"]["headers"]}

        email_list.append({
            "id": m["id"],
            "sender": headers.get("from"),
            "subject": headers.get("subject"),
            "snippet": msg.get("snippet", ""),
            "date": headers.get("date", "")
        })

    return render_template("emails.html", emails=email_list)


@app.route("/preview_reply/<msg_id>")
def preview_reply(msg_id):
    try:
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
        service = build("gmail", "v1", credentials=creds)

        msg = service.users().messages().get(
            userId="me", id=msg_id, format="full"
        ).execute()

        body = extract_email_body(msg.get("payload", {}))
        
        # Store the original email body in session for regeneration
        session["original_email"] = body
        session["msg_id"] = msg_id
        
        # Generate AI reply
        ai_reply = generate_ai_reply_local(body)
        session["reply_text"] = ai_reply

        return render_template("reply.html",
                               original=body,
                               reply=ai_reply,
                               msg_id=msg_id)
    except Exception as e:
        error_msg = str(e)
        print(f"Error in preview_reply: {error_msg}")
        return render_template("error.html", error=error_msg)


@app.route("/regenerate_reply/<msg_id>", methods=["POST"])
def regenerate_reply(msg_id):
    """API endpoint to regenerate the reply"""
    try:
        # Get the original email from session
        original_email = session.get("original_email")
        
        if not original_email:
            return jsonify({"error": "Original email not found"}), 400
        
        # Generate new AI reply
        ai_reply = generate_ai_reply_local(original_email)
        session["reply_text"] = ai_reply
        
        return jsonify({"reply": ai_reply})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/send_reply/<msg_id>", methods=["POST"])
def send_reply(msg_id):
    reply_text = request.form.get("reply_text", "")

    creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    service = build("gmail", "v1", credentials=creds)

    msg = service.users().messages().get(
        userId="me", id=msg_id, format="full"
    ).execute()

    payload = msg["payload"]
    headers = {h["name"].lower(): h["value"] for h in payload["headers"]}

    sender = headers.get("from")
    subject = headers.get("subject")
    message_id = headers.get("message-id")

    mime = build_reply_message(sender, "me", subject, message_id, reply_text)

    service.users().messages().send(
        userId="me",
        body=mime
    ).execute()

    return render_template("success.html")


if __name__ == "__main__":
    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
    app.run(port=5000, debug=True)
import subprocess
import requests
import json

def generate_ai_reply_local(email_text):
    prompt = f"Write a short, professional email. Politely say no to all kind of advertising emails reply:\n\nEmail:\n{email_text}\n\nReply:"
    
    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "llama3",
                "prompt": prompt,
                "stream": False
            },
            timeout=300
        )
        
        if response.status_code == 200:
            result = response.json()
            reply = result.get("response", "").strip()
            return reply if reply else "Unable to generate reply. Please try again."
        else:
            print(f"Ollama API error: {response.status_code}")
            return "Unable to generate reply. Please make sure Ollama is running."
    except requests.exceptions.ConnectionError:
        print("Could not connect to Ollama. Make sure Ollama is running with: ollama serve")
        return "Unable to generate reply. Ollama is not running. Please start it with: ollama serve"
    except requests.exceptions.Timeout:
        print("Ollama request timed out")
        return "The AI is taking too long to respond. Please try again."
    except Exception as e:
        print(f"Exception in generate_ai_reply_local: {e}")
        return f"Error generating reply: {str(e)}"

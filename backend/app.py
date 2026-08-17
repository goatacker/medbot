from flask import Flask, request, jsonify, render_template, session
import os
import re
from datetime import datetime

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

try:
    import google.generativeai as genai
    GOOGLE_AVAILABLE = True
except ImportError:
    GOOGLE_AVAILABLE = False

template_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'templates')

app = Flask(__name__, template_folder=template_dir)
app.secret_key = os.urandom(24)

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")

openai_client = None
google_client = None

if OPENAI_AVAILABLE and OPENAI_API_KEY:
    try:
        openai_client = OpenAI(api_key=OPENAI_API_KEY)
        openai_client.models.list()
        print("✓ OpenAI client initialized")
    except Exception as e:
        print(f"✗ OpenAI error: {e}")
        openai_client = None

if GOOGLE_AVAILABLE and GOOGLE_API_KEY:
    try:
        genai.configure(api_key=GOOGLE_API_KEY)
        google_client = genai.GenerativeModel('gemini-pro')
        print("✓ Google Gemini client initialized")
    except Exception as e:
        print(f"✗ Google error: {e}")
        google_client = None

MEDICAL_SYSTEM_PROMPT = """You are MedBot, an AI-powered medical assistant designed to help users with health-related queries.

IMPORTANT GUIDELINES:
1. Always include a disclaimer that you are NOT a doctor and users should consult healthcare professionals
2. Never provide specific medical diagnoses - suggest seeing a doctor instead
3. For symptoms, provide general information and advise professional consultation
4. Include emergency warnings when users describe serious symptoms
5. Be empathetic, clear, and professional in all responses
6. Use simple language that anyone can understand
7. Structure responses with: Brief answer, Details, Disclaimer, When to see a doctor

EMERGENCY INDICATORS - Always warn users to seek immediate help if they mention:
- Chest pain or pressure
- Difficulty breathing
- Severe bleeding
- Signs of stroke (face drooping, arm weakness, speech difficulty)
- Loss of consciousness
- Severe allergic reactions
- Signs of heart attack

Start each response with a brief summary, then provide details. Always end with a clear disclaimer."""

QUICK_RESPONSES = {
    "emergency": "⚠️ If you're experiencing a medical emergency, please call your local emergency number immediately (911 in the US) or go to the nearest emergency room.",
    "not_diagnosis": "I cannot provide a medical diagnosis. Please consult a qualified healthcare provider for proper evaluation.",
    "general_info": "I'm providing general health information only. This is not a substitute for professional medical advice."
}


def sanitize_input(user_message):
    sanitized = re.sub(r'[<>{}]', '', user_message)
    return sanitized[:2000].strip()


def is_emergency_query(message):
    emergency_keywords = [
        'chest pain', 'heart attack', 'stroke', 'bleeding', 'unconscious',
        'not breathing', 'cannot breathe', 'severe allergy', 'overdose',
        'poison', 'emergency', 'dying', 'suicide', 'self-harm'
    ]
    message_lower = message.lower()
    return any(keyword in message_lower for keyword in emergency_keywords)


def get_ai_response(messages):
    if openai_client:
        try:
            response = openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages[-10:],
                temperature=0.7,
                max_tokens=500
            )
            return response.choices[0].message.content, None
        except Exception as e:
            error_msg = str(e)
            if "quota" in error_msg.lower() or "429" in error_msg:
                print("OpenAI quota exceeded, trying other providers...")
            else:
                print(f"OpenAI error: {error_msg}")
    
    if google_client:
        try:
            prompt = "\n".join([f"{m['role']}: {m['content']}" for m in messages[-5:]])
            response = google_client.generate_content(prompt)
            return response.text, None
        except Exception as e:
            print(f"Google Gemini error: {e}")
    
    try:
        import requests
        ollama_response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "medical",
                "prompt": messages[-1]['content'],
                "stream": False
            },
            timeout=30
        )
        if ollama_response.status_code == 200:
            return ollama_response.json().get('response', ''), None
    except:
        pass
    
    return None, "No AI service available. Please configure an API key."


@app.route("/")
def home():
    if 'chat_history' not in session:
        session['chat_history'] = [
            {"role": "system", "content": MEDICAL_SYSTEM_PROMPT}
        ]
    return render_template("index.html")


@app.route("/chat", methods=["POST"])
def chat():
    try:
        user_message = request.json.get("message", "").strip()
        
        if not user_message:
            return jsonify({"reply": "Please enter a message.", "error": False})
        
        if len(user_message) < 2:
            return jsonify({"reply": "Please provide more details.", "error": False})
        
        user_message = sanitize_input(user_message)
        
        if is_emergency_query(user_message):
            return jsonify({
                "reply": f"{QUICK_RESPONSES['emergency']}\n\n{QUICK_RESPONSES['not_diagnosis']}",
                "is_emergency": True
            })
        
        if 'chat_history' not in session:
            session['chat_history'] = [
                {"role": "system", "content": MEDICAL_SYSTEM_PROMPT}
            ]
        
        session['chat_history'].append({"role": "user", "content": user_message})
        
        bot_reply, error = get_ai_response(session['chat_history'])
        
        if error:
            fallback_responses = {
                "headache": "Headaches can have many causes including stress, dehydration, lack of sleep, or sinus issues. Rest, hydration, and over-the-counter pain relievers may help. See a doctor if it's severe or persistent. Disclaimer: This is general information only.",
                "fever": "Fever is often a sign of infection. Stay hydrated, rest, and take fever-reducing medication if needed. Seek medical attention if fever exceeds 103°F (39.4°C) or persists more than 3 days. Disclaimer: This is general information only.",
                "cough": "A cough can be caused by allergies, cold, flu, or other respiratory issues. Stay hydrated and rest. See a doctor if it lasts more than 3 weeks or is accompanied by difficulty breathing. Disclaimer: This is general information only.",
                "cold": "The common cold usually lasts 7-10 days. Rest, stay hydrated, and use over-the-counter medications for symptoms. See a doctor if symptoms worsen after 10 days. Disclaimer: This is general information only.",
                "flu": "Flu symptoms include fever, body aches, and fatigue. Rest, stay hydrated, and consider antiviral medications within 48 hours. Seek emergency care for difficulty breathing. Disclaimer: This is general information only.",
                "stomach": "Stomach issues can be caused by food poisoning, viruses, or stress. Rest, stay hydrated with clear fluids, and eat bland foods. See a doctor if symptoms persist more than 2 days. Disclaimer: This is general information only.",
                "diarrhea": "Stay hydrated with electrolyte solutions, eat bland foods, and avoid dairy. Seek medical attention if it lasts more than 3 days or you see blood. Disclaimer: This is general information only.",
                "nausea": "Nausea can be caused by many factors. Try ginger tea, small frequent meals, and rest. Seek medical attention if persistent or accompanied by severe pain. Disclaimer: This is general information only.",
                "pain": "For general pain, over-the-counter pain relievers can help. Rest and apply ice or heat as appropriate. See a doctor if pain is severe or persistent. Disclaimer: This is general information only.",
                "sore throat": "Sore throat can be caused by viruses or bacteria. Drink warm liquids, rest, and use throat lozenges. See a doctor if it lasts more than a week. Disclaimer: This is general information only.",
                "allergy": "Allergies can be managed with antihistamines. Avoid known triggers and keep windows closed during high pollen counts. See an allergist for testing. Disclaimer: This is general information only.",
                "anxiety": "Practice deep breathing, exercise regularly, and maintain a healthy sleep schedule. Consider talking to a mental health professional if symptoms interfere with daily life. Disclaimer: This is general information only.",
                "depression": "Reach out to a mental health professional for support. Exercise, social connection, and healthy routines can help. If having thoughts of self-harm, call emergency services immediately. Disclaimer: This is general information only.",
                "diabetes": "Monitor blood sugar levels, maintain a healthy diet, and exercise regularly. Follow your doctor's prescribed treatment plan. Disclaimer: This is general information only.",
                "blood pressure": "Reduce sodium intake, exercise regularly, and manage stress. Have your blood pressure checked regularly. Disclaimer: This is general information only.",
                "default": "I understand you're seeking medical information. Disclaimer: I'm an AI assistant, not a doctor. For accurate diagnosis and treatment, please consult a healthcare professional. For medical emergencies, call 911 immediately."
            }
            
            user_lower = user_message.lower()
            for key, response in fallback_responses.items():
                if key in user_lower:
                    bot_reply = response
                    break
            else:
                bot_reply = fallback_responses["default"]
        
        session['chat_history'].append({"role": "assistant", "content": bot_reply})
        
        if len(session['chat_history']) > 21:
            session['chat_history'] = [session['chat_history'][0]] + session['chat_history'][-20:]
        
        return jsonify({
            "reply": bot_reply,
            "timestamp": datetime.now().strftime("%H:%M"),
            "error": False
        })
        
    except Exception as e:
        error_message = str(e)
        print(f"ERROR: {error_message}")
        return jsonify({
            "reply": f"⚠️ An error occurred. Please try again.",
            "error": True
        })


@app.route("/clear", methods=["POST"])
def clear_chat():
    session['chat_history'] = [
        {"role": "system", "content": MEDICAL_SYSTEM_PROMPT}
    ]
    return jsonify({"success": True})


@app.route("/quick-action", methods=["POST"])
def quick_action():
    action = request.json.get("action", "")
    
    quick_prompts = {
        "symptoms": "What are common symptoms I should watch for?",
        "first_aid": "Provide some basic first aid tips.",
        "medications": "What are some general things to know about medications?",
        "when_doctor": "When should I see a doctor?",
        "preventive": "What are some preventive health measures?",
        "nutrition": "What are some basic nutrition and healthy eating tips?",
        "exercise": "What are the benefits of regular exercise?",
        "stress": "How can I manage stress effectively?"
    }
    
    if action in quick_prompts:
        return jsonify({"prompt": quick_prompts[action]})
    
    return jsonify({"prompt": ""})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"\n{'='*50}")
    print("MedBot AI Medical Assistant")
    print(f"{'='*50}")
    print(f"Server running at: http://127.0.0.1:{port}")
    print(f"OpenAI: {'✓ Available' if openai_client else '✗ Not available'}")
    print(f"Google Gemini: {'✓ Available' if google_client else '✗ Not available'}")
    print(f"{'='*50}\n")
    app.run(debug=True, host="0.0.0.0", port=port)

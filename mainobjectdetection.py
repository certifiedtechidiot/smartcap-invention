import RPi.GPIO as GPIO
import time
import cv2
import requests
import base64
from gtts import gTTS
import os

# === SETUP ===
BUTTON_PIN = 17
API_KEY = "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"  # Replace this
GPIO.setmode(GPIO.BCM)
GPIO.setup(BUTTON_PIN, GPIO.IN)


MODES = ["Text Reader", "Scene Describer", "Object Detector"]
current_mode_index = 0
mode_selected = False


def capture_image(filename="image.jpg"):
    cam = cv2.VideoCapture(0, cv2.CAP_V4L2)  # Use V4L2 for better compatibility
    time.sleep(2)
    for _ in range(5):  # Skip garbage frames
        cam.read()
    ret, frame = cam.read()
    if ret:
        frame = cv2.resize(frame, (640, 480))
        cv2.imwrite(filename, frame)
        print("✅ Image captured and saved.")
    else:
        print("❌ Failed to capture image.")
    cam.release()


def encode_image(img_path):
    with open(img_path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def ask_openrouter(image_path, prompt):
    if not os.path.exists(image_path):
        print("❌ Image file missing.")
        return "Image not found."

    size = os.path.getsize(image_path)
    if size < 10000:
        print("❌ Image too small (likely blank).")
        return "Image too small. Likely blank."

    try:
        encoded = encode_image(image_path)
        headers = {
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json"
        }
        body = {
            "model": "allenai/molmo-2-8b:free",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}
                    ]
                }
            ],
            "max_tokens": 500
        }
        response = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=body)
        if response.ok:
            reply = response.json()["choices"][0]["message"]["content"]
            print("🧠 LLM Reply:", reply)
            return reply
        else:
            print("❌ API Error:", response.status_code, response.text)
            return "API call failed."
    except Exception as e:
        print("❌ Exception:", str(e))
        return "API connection error."


def speak(text):
    if not text.strip():
        print("⚠️ No text to speak.")
        return
    tts = gTTS(text=text, lang='en')
    tts.save("response.mp3")
    os.system("mpg123 response.mp3")
    os.remove("response.mp3")


def get_prompt(mode):
    if mode == "Text Reader":
        return "Read only clear visible English text from this image. No extra info."
    elif mode == "Scene Describer":
        return "Describe what is happening in this image clearly. in 50 word max,use simple modern english"
    elif mode == "Object Detector":
        return "Identify and describe the clear object in the center of this image in 50 word max,use simple modern english"


def is_bad_response(text):
    keywords = ["can't see", "no image", "unclear", "sorry", "unfortunately", "cannot determine", "image is not clear"]
    return any(k in text.lower() for k in keywords) or len(text.strip()) < 5


# === MAIN LOOP ===
speak("E-Vision stick activated")
speak(f"Current mode is {MODES[current_mode_index]}")

while True:
    # Wait for button press
    while GPIO.input(BUTTON_PIN) == GPIO.HIGH:
        time.sleep(0.05)

    press_start = time.time()
    while GPIO.input(BUTTON_PIN) == GPIO.LOW:
        time.sleep(0.01)
        if time.time() - press_start >= 2 and not mode_selected:
            mode_selected = True
            break

    press_duration = time.time() - press_start

    if not mode_selected:
        if press_duration < 2:
            current_mode_index = (current_mode_index + 1) % len(MODES)
            speak(f"Mode: {MODES[current_mode_index]}")
        continue

    # === INSIDE SELECTED MODE ===
    speak(f"{MODES[current_mode_index]} started. Tap <3s to click. Hold >3s to exit.")

    while True:
        while GPIO.input(BUTTON_PIN) == GPIO.HIGH:
            time.sleep(0.05)

        press_in_mode = time.time()
        while GPIO.input(BUTTON_PIN) == GPIO.LOW:
            time.sleep(0.01)
            if time.time() - press_in_mode >= 3:
                speak("Exiting mode.")
                mode_selected = False
                break

        if not mode_selected:
            break

        if time.time() - press_in_mode < 3:
            while True:
                speak("Capturing image...")
                capture_image("image.jpg")

                if not os.path.exists("image.jpg") or os.path.getsize("image.jpg") < 10000:
                    speak("Camera error or image is blank. Try again with better lighting.")
                    break

                prompt = get_prompt(MODES[current_mode_index])
                response = ask_openrouter("image.jpg", prompt)

                if is_bad_response(response):
                    speak("Image unclear. Please click image again with better lighting.")
                else:
                    speak(response)

                    speak("Hold to exit. Tap to describe again.")
                    break

            # Pause logic
            while True:
                while GPIO.input(BUTTON_PIN) == GPIO.HIGH:
                    time.sleep(0.05)

                inner_press_start = time.time()
                while GPIO.input(BUTTON_PIN) == GPIO.LOW:
                    time.sleep(0.01)
                    if time.time() - inner_press_start >= 3:
                        speak("Exiting mode.")
                        mode_selected = False
                        break

                if not mode_selected:
                   break
                else:
                    break

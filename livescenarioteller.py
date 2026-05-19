import time
import cv2
import requests
import base64
from gtts import gTTS
import os
import RPi.GPIO as GPIO

API_KEY = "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"

# ========= GPIO SETUP =========

TOUCH_PIN = 17

GPIO.setmode(GPIO.BCM)
GPIO.setup(TOUCH_PIN, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)


def is_touched():
    return GPIO.input(TOUCH_PIN) == GPIO.HIGH


# ========= CAMERA =========

def capture_image(filename="image.jpg"):

    cam = cv2.VideoCapture(0, cv2.CAP_V4L2)

    time.sleep(2)

    for _ in range(5):
        cam.read()

    ret, frame = cam.read()

    if ret:
        frame = cv2.resize(frame, (640, 480))
        cv2.imwrite(filename, frame)

    cam.release()


# ========= ENCODE =========

def encode_image(img_path):
    with open(img_path, "rb") as f:
        return base64.b64encode(f.read()).decode()


# ========= OPENROUTER =========

def ask_openrouter(image_path, prompt):

    if not os.path.exists(image_path) or os.path.getsize(image_path) < 10000:
        return "Image too small."

    encoded = encode_image(image_path)

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    body = {
        "model": "qwen/qwen2.5-vl-32b-instruct:free",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}
                ]
            }
        ],
        "max_tokens": 200
    }

    try:
        res = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            json=body,
            timeout=60
        )

        if res.ok:
            return res.json()["choices"][0]["message"]["content"]

        return "API failed."

    except:
        return "API error."


# ========= SPEECH =========

def speak(text):

    if not text.strip():
        return

    tts = gTTS(text=text, lang='en')
    tts.save("tts.mp3")

    os.system("mpg123 tts.mp3 > /dev/null 2>&1")

    os.remove("tts.mp3")


# ========= PROMPT =========

def get_prompt():
    return ("Describe the full visible scene in under 30 words "
            "using simple modern English.")


# ========= HOLD TOUCH FOR 3 SEC =========

def wait_for_3s_hold():

    speak("Hold the sensor for three seconds to start.")

    hold_start = None

    while True:

        if is_touched():

            if hold_start is None:
                hold_start = time.time()

            elif time.time() - hold_start >= 3:
                return

        else:
            hold_start = None

        time.sleep(0.05)


# ========= LIVE MODE =========

def live_scenario_teller():

    speak("Live scenario teller started.")
    speak("Double tap sensor to exit.")

    last_capture_time = 0
    interval = 10
    press_times = []

    while True:

        current_time = time.time()

        # DOUBLE TAP DETECTION
        if is_touched():

            press_times.append(current_time)

            # wait until finger removed (prevents long press counting twice)
            while is_touched():
                time.sleep(0.05)

            press_times = [t for t in press_times if current_time - t <= 1]

            if len(press_times) >= 2:
                speak("Exiting live scenario teller.")
                return

        # CAPTURE EVERY 10 SEC
        if current_time - last_capture_time >= interval:

            last_capture_time = current_time

            capture_image("image.jpg")

            response = ask_openrouter("image.jpg", get_prompt())

            if not response.strip() or "error" in response.lower():
                speak("Scene unclear.")
                continue

            lowered = response.lower()

            if any(w in lowered for w in
                   ["road", "vehicle", "traffic", "car", "bus", "bike"]):

                speak("Warning. " + response)
                speak("Be careful.")

            else:
                speak(response)

        time.sleep(0.1)


# ========= MAIN =========

if __name__ == "__main__":

    try:

        while True:
            wait_for_3s_hold()
            live_scenario_teller()

    finally:
        GPIO.cleanup()
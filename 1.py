import RPi.GPIO as GPIO
import time
import cv2
import requests
import base64
from gtts import gTTS
import os
import threading
from queue import Queue
from datetime import datetime

########################################
# LOGGER
########################################

def log(msg):
    t = datetime.now().strftime("%H:%M:%S")
    print(f"[{t}] {msg}")

########################################
# CONFIG
########################################

BUTTON_PIN = 17

API_KEY = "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"   # <-- paste locally

GPIO.setmode(GPIO.BCM)
GPIO.setup(BUTTON_PIN, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)

# ORDER FIXED
MODES = [
    "Scene Describer",
    "Object Detector",
    "Text Reader",
    "Live Scenario Teller"
]

current_mode_index = 0
device_state = "MODE_SELECT"
live_flag = False

########################################
# SPEECH
########################################

speech_queue = Queue()

def speech_worker():
    while True:
        text = speech_queue.get()
        try:
            filename = f"speech_{int(time.time()*1000)}.mp3"
            gTTS(text=text, lang='en').save(filename)
            os.system(f"mpg123 -q {filename}")
            os.remove(filename)
        except Exception as e:
            log(f"SPEECH ERROR → {e}")
        speech_queue.task_done()

threading.Thread(target=speech_worker, daemon=True).start()

def speak(text):
    log(f"SPEAK → {text}")
    speech_queue.put(text)

########################################
# CAMERA
########################################

def capture_image():
    cam = cv2.VideoCapture(0, cv2.CAP_V4L2)

    if not cam.isOpened():
        log("Camera failed")
        return False

    time.sleep(1.5)

    for _ in range(4):
        cam.read()

    ret, frame = cam.read()

    if ret:
        cv2.imwrite("image.jpg", frame)

    cam.release()
    return ret

########################################
# PROMPTS
########################################

def get_prompt(mode):

    if mode == "Scene Describer":
        return "Describe this scene clearly in under 45 words. Mention colors, important objects, and spatial layout."

    if mode == "Object Detector":
        return "Identify the main object and briefly describe its color and position."

    if mode == "Text Reader":
        return "Read only the clear English text visible in this image."

    if mode == "Live Scenario Teller":
        return (
            "You are assisting a blind person. "
            "Describe the surroundings in 2 to 3 short sentences. "
            "Mention colors, obstacles, nearby objects, and general layout. "
            "Be clear, practical, and easy to imagine."
        )

########################################
# API
########################################

def encode_image(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()

def ask_llm():

    prompt = get_prompt(MODES[current_mode_index])
    encoded = encode_image("image.jpg")

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    body = {
        "model": "qwen/qwen3-vl-30b-a3b-thinking",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}
            ]
        }],
        "max_tokens": 250
    }

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            json=body,
            timeout=60
        )

        if response.ok:
            return response.json()["choices"][0]["message"]["content"]

    except Exception as e:
        log(f"API ERROR → {e}")

    return "I could not understand the scene."

########################################
# WORKER
########################################

task_queue = Queue()

def worker():
    global device_state

    while True:
        task = task_queue.get()

        device_state = "BUSY"

        speak("Capturing image")

        if capture_image():
            reply = ask_llm()
            speak(reply)

        else:
            speak("Camera error")

        if live_flag:
            device_state = "LIVE"
        else:
            device_state = "READY"
            speak("Tap again to capture. Hold to exit.")

        task_queue.task_done()

threading.Thread(target=worker, daemon=True).start()

########################################
# LIVE MODE
########################################

def live_worker():
    global live_flag

    speak("Live scenario started")

    while live_flag:

        # wait until speech finishes
        speech_queue.join()

        if not live_flag:
            break

        task_queue.put("live")

        # PERFECT cognitive gap
        for _ in range(6):
            if not live_flag:
                break
            time.sleep(1)

    speak("Exiting live mode")

########################################
# BUTTON LOGIC
########################################

press_start = 0
hold_triggered = False

def touch_callback(channel):

    global press_start, hold_triggered
    global device_state, current_mode_index, live_flag

    if GPIO.input(BUTTON_PIN) == 1:
        press_start = time.time()
        hold_triggered = False

        def hold_checker():
            global hold_triggered, device_state, live_flag

            while GPIO.input(BUTTON_PIN) == 1:

                if not hold_triggered and time.time() - press_start > 2:

                    hold_triggered = True

                    selected = MODES[current_mode_index]

                    if device_state == "MODE_SELECT":

                        if selected == "Live Scenario Teller":
                            live_flag = True
                            device_state = "LIVE"
                            threading.Thread(target=live_worker, daemon=True).start()
                        else:
                            device_state = "READY"
                            speak(f"{selected} started")

                    else:
                        live_flag = False
                        device_state = "MODE_SELECT"
                        speak("Exited mode")

                    return

                time.sleep(0.05)

        threading.Thread(target=hold_checker, daemon=True).start()

    else:

        if hold_triggered:
            return

        if device_state == "MODE_SELECT":
            current_mode_index = (current_mode_index + 1) % len(MODES)
            speak(MODES[current_mode_index])

        elif device_state == "READY":
            task_queue.put("capture")

GPIO.add_event_detect(
    BUTTON_PIN,
    GPIO.BOTH,
    callback=touch_callback,
    bouncetime=180
)

########################################
# START
########################################

speak("E vision stick activated")
speak(f"Current mode is {MODES[current_mode_index]}")

try:
    while True:
        time.sleep(1)

except KeyboardInterrupt:
    GPIO.cleanup()
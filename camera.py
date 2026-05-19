import RPi.GPIO as GPIO
import time
import cv2
import requests
import base64
from gtts import gTTS
import os
import threading
from queue import Queue

BUTTON_PIN = 17
API_KEY = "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"

GPIO.setmode(GPIO.BCM)
GPIO.setup(BUTTON_PIN, GPIO.IN)

MODES = ["Text Reader", "Scene Describer", "Object Detector"]

current_mode_index = 0
device_state = "MODE_SELECT"  
# MODE_SELECT → choosing mode
# READY → inside mode
# BUSY → processing image


########################################
# SPEECH QUEUE (Prevents overlap)
########################################

speech_queue = Queue()

def speech_worker():
    while True:
        text = speech_queue.get()

        try:
            filename = f"speech_{int(time.time()*1000)}.mp3"

            tts = gTTS(text=text, lang='en')
            tts.save(filename)

            os.system(f"mpg123 -q {filename}")

            os.remove(filename)

        except Exception as e:
            print("Speech error:", e)

        speech_queue.task_done()


threading.Thread(target=speech_worker, daemon=True).start()


def speak(text):
    speech_queue.put(text)


########################################
# CAMERA
########################################

def capture_image():

    cam = cv2.VideoCapture(0, cv2.CAP_V4L2)

    time.sleep(1.2)

    for _ in range(4):
        cam.read()

    ret, frame = cam.read()

    if ret:
        frame = cv2.resize(frame, (640, 480))
        cv2.imwrite("image.jpg", frame)

    cam.release()

    return ret


########################################
# API
########################################

def encode_image(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def get_prompt(mode):

    if mode == "Text Reader":
        return "Read only the clear English text from this image."

    if mode == "Scene Describer":
        return "Describe what is happening in this image in under 40 words using simple English."

    return "Identify the main object in the center of the image in under 30 words."


def ask_llm():

    prompt = get_prompt(MODES[current_mode_index])
    encoded = encode_image("image.jpg")

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    body = {
        "model": "allenai/molmo-2-8b:free",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}
            ]
        }],
        "max_tokens": 200
    }

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            json=body,
            timeout=15
        )

        if response.ok:
            return response.json()["choices"][0]["message"]["content"]

    except:
        pass

    return "I could not understand the image."


########################################
# WORKER THREAD (Heavy Tasks)
########################################

task_queue = Queue()

def worker():

    global device_state

    while True:

        task_queue.get()

        device_state = "BUSY"

        speak("Capturing image")

        if not capture_image():
            speak("Camera error")
            device_state = "READY"
            continue

        reply = ask_llm()

        speak(reply)
        speak("Tap again to capture. Hold to exit.")

        device_state = "READY"

        task_queue.task_done()


threading.Thread(target=worker, daemon=True).start()


########################################
# TOUCH INTERRUPT
########################################

press_start = 0

def touch_callback(channel):

    global press_start
    global current_mode_index
    global device_state

    if GPIO.input(BUTTON_PIN) == 1:
        press_start = time.time()

    else:

        press_time = time.time() - press_start

        ### LONG HOLD
        if press_time > 2:

            if device_state == "READY":
                speak("Exiting mode")
                device_state = "MODE_SELECT"

            elif device_state == "MODE_SELECT":
                device_state = "READY"
                speak(f"{MODES[current_mode_index]} started")

        ### SHORT TAP
        else:

            if device_state == "MODE_SELECT":

                current_mode_index = (current_mode_index + 1) % len(MODES)
                speak(MODES[current_mode_index])

            elif device_state == "READY":

                if device_state != "BUSY":
                    task_queue.put("capture")


GPIO.add_event_detect(
    BUTTON_PIN,
    GPIO.BOTH,
    callback=touch_callback,
    bouncetime=250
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

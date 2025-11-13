import RPi.GPIO as GPIO
import cv2
import numpy as np
import os
import serial
import time
import threading
import io
from datetime import datetime
from flask import Flask, render_template, Response, request, jsonify
from flask_socketio import SocketIO
import picamera

# ==================== MOTOR DRIVER SETUP ====================

MOTOR_PINS = {
    "IN1": 17,
    "IN2": 27,
    "IN3": 22,
    "IN4": 23,
}

GPIO.setmode(GPIO.BCM)
for pin in MOTOR_PINS.values():
    GPIO.setup(pin, GPIO.OUT)

def stop_motors():
    for pin in MOTOR_PINS.values():
        GPIO.output(pin, GPIO.LOW)

def forward():
    GPIO.output(MOTOR_PINS["IN1"], GPIO.HIGH)
    GPIO.output(MOTOR_PINS["IN2"], GPIO.LOW)
    GPIO.output(MOTOR_PINS["IN3"], GPIO.HIGH)
    GPIO.output(MOTOR_PINS["IN4"], GPIO.LOW)

def backward():
    GPIO.output(MOTOR_PINS["IN1"], GPIO.LOW)
    GPIO.output(MOTOR_PINS["IN2"], GPIO.HIGH)
    GPIO.output(MOTOR_PINS["IN3"], GPIO.LOW)
    GPIO.output(MOTOR_PINS["IN4"], GPIO.HIGH)

def left():
    GPIO.output(MOTOR_PINS["IN1"], GPIO.HIGH)
    GPIO.output(MOTOR_PINS["IN2"], GPIO.LOW)
    GPIO.output(MOTOR_PINS["IN3"], GPIO.LOW)
    GPIO.output(MOTOR_PINS["IN4"], GPIO.HIGH)

def right():
    GPIO.output(MOTOR_PINS["IN1"], GPIO.LOW)
    GPIO.output(MOTOR_PINS["IN2"], GPIO.HIGH)
    GPIO.output(MOTOR_PINS["IN3"], GPIO.HIGH)
    GPIO.output(MOTOR_PINS["IN4"], GPIO.LOW)

# ==================== Flask + SocketIO ====================

app = Flask(__name__)
socketio = SocketIO(app)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/video_feed")
def video_feed():
    return Response(gen_frames(), mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/control_motor", methods=["POST"])
def control_motor():
    data = request.json
    direction = data.get("direction")

    if direction == "forward":
        forward()
    elif direction == "backward":
        backward()
    elif direction == "left":
        left()
        time.sleep(3)
    elif direction == "right":
        right()
        time.sleep(3)
    else:
        stop_motors()

    return jsonify({"message": f"Robot moving {direction}."})

def gen_frames():
    with picamera.PiCamera(resolution="640x480", framerate=24) as camera:
        stream = io.BytesIO()
        for _ in camera.capture_continuous(stream, format="jpeg", use_video_port=True):
            stream.seek(0)
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n" + stream.read() + b"\r\n")
            stream.seek(0)
            stream.truncate()

# ==================== GSM SETUP ====================

gsm = serial.Serial("/dev/ttyS0", baudrate=9600, timeout=1)

def send_sms(message, phone_number="+917887311508"):
    gsm.write(b'AT+CMGF=1\r')
    time.sleep(1)
    gsm.write(f'AT+CMGS="{phone_number}"\r'.encode())
    time.sleep(1)
    gsm.write(f"{message}\x1A".encode())
    time.sleep(3)
    print("SMS sent successfully!")

# ==================== Pothole Detection ====================

save_path = "/home/STUDENT/Desktop/Potholeimages"
if not os.path.exists(save_path):
    os.makedirs(save_path)

cap = cv2.VideoCapture(0)
cap.set(3, 160)
cap.set(4, 120)

def save_pothole_image(image):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{save_path}/pothole_{timestamp}.jpg"
    cv2.imwrite(filename, image)
    print(f"Image saved: {filename}")
    return filename

last_sms_time = 0
SMS_COOLDOWN = 30  # seconds

def detect_potholes():
    global last_sms_time

    while True:
        ret, frame = cap.read()
        if not ret:
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 150)

        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            area = cv2.contourArea(contour)

            if area > 800:
                x, y, w, h = cv2.boundingRect(contour)
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 0, 255), 2)
                cv2.putText(frame, "Pothole", (x, y - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)

                save_pothole_image(frame)

                current_time = time.time()

                # SMS cooldown logic
                if current_time - last_sms_time > SMS_COOLDOWN:
                    sms_message = (
                        "Pothole detected! Location: 858W+745, Extn, Vidyanagar, "
                        "Banwadi, Karad, Maharashtra 415124. "
                        "Map Link: https://maps.app.goo.gl/ikuQgwrh7kjfGmgH7"
                    )
                    send_sms(sms_message)
                    last_sms_time = current_time
                else:
                    print("Pothole detected, SMS cooldown active.")

        cv2.imshow("Pothole Detection", frame)
        cv2.waitKey(1)

# Run pothole thread
pothole_thread = threading.Thread(target=detect_potholes, daemon=True)
pothole_thread.start()

# ==================== MAIN ====================

if __name__ == "__main__":
    try:
        socketio.run(app, host="0.0.0.0", port=5000)
    except KeyboardInterrupt:
        GPIO.cleanup()
        cap.release()
        cv2.destroyAllWindows()

"""Öppnar iPhonen eller en annan kamera via macOS."""

import os
import threading

import AVFoundation as AV
import cv2


def list_cameras():
    # OpenCV numrerar kamerorna efter uniqueID.
    devices = AV.AVCaptureDevice.devicesWithMediaType_(AV.AVMediaTypeVideo)
    return [str(d.localizedName()) for d in sorted(devices, key=lambda d: str(d.uniqueID()))]


def request_permission(timeout=60):
    status = AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeVideo)
    if status == 0:
        print("Godkänn kameraåtkomst i rutan som macOS visar ...", flush=True)
        done = threading.Event()
        AV.AVCaptureDevice.requestAccessForMediaType_completionHandler_(AV.AVMediaTypeVideo, lambda ok: done.set())
        done.wait(timeout)
        status = AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeVideo)
    return status == 3


def open_camera(name="iphone"):
    """Öppnar kameran vars namn innehåller `name`. Ger (kamera, fullständigt namn)."""
    names = list_cameras()
    print("Kameror:", ", ".join(names) or "inga")
    index = next((i for i, n in enumerate(names) if name.lower() in n.lower()), None)
    if index is None:
        raise SystemExit(f"Hittar ingen kamera som matchar '{name}'. Lås iPhonen, håll den nära Macen och ha Bluetooth och wifi på.")
    if not request_permission():
        raise SystemExit("Kameraåtkomst saknas. Starta om och svara på frågan, eller slå på den i Systeminställningar > Integritet och säkerhet > Kamera.")
    os.environ["OPENCV_AVFOUNDATION_SKIP_AUTH"] = "1"
    cap = cv2.VideoCapture(index, cv2.CAP_AVFOUNDATION)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1440)
    if not cap.isOpened():
        raise SystemExit("Kunde inte öppna kameran.")
    return cap, names[index]

"""Tworzy film_testowy.mp4: 5 s spokojnej sceny, potem 5 s migoczącego "płomienia".
Do sprawdzenia kamera_ai.py bez kamery:  python3 zrob_film_testowy.py && python3 kamera_ai.py film_testowy.mp4
"""
import cv2
import numpy as np

fps, w, h = 15, 640, 480
film = cv2.VideoWriter("film_testowy.mp4", cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
rng = np.random.default_rng(0)
for i in range(fps * 10):
    klatka = np.full((h, w, 3), (90, 80, 70), np.uint8)
    cv2.rectangle(klatka, (60, 300), (580, 470), (60, 50, 40), -1)  # "biurko"
    if i >= fps * 5:
        for _ in range(12):  # migoczące jęzory ognia
            cx, cy = 320 + int(rng.normal(0, 25)), 300 - int(abs(rng.normal(40, 30)))
            cv2.ellipse(klatka, (cx, cy), (int(rng.uniform(15, 35)), int(rng.uniform(30, 80))),
                        0, 0, 360, (0, int(rng.uniform(90, 220)), 255), -1)
        klatka = cv2.GaussianBlur(klatka, (9, 9), 0)
    film.write(klatka)
film.release()
print("zapisano film_testowy.mp4")

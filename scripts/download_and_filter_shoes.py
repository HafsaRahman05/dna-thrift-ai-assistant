import os
import cv2
import requests
import numpy as np
from pathlib import Path
from PIL import Image
from rembg import remove
from io import BytesIO

# ==========================
# CONFIG
# ==========================
PEXELS_API_KEY = "u45GMA5fmZygRI6PJmfIbXxCLqtmhGV83nvL0T5Tetc1HbjaYvpZKKLc"

SEARCH_TERMS = [
    "single sneaker isolated white background",
    "shoe product photography",
    "shoe side view white background",
    "running shoe isolated",
    "casual sneaker isolated",
    "sports shoe product",
]

PER_QUERY = 20

RAW_DIR = Path("data/raw_shoes")
FINAL_DIR = Path("data/clean_shoes")

RAW_DIR.mkdir(parents=True, exist_ok=True)
FINAL_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "Authorization": PEXELS_API_KEY
}


# ==========================
# BLUR DETECTION
# ==========================
def is_blurry(image_path, threshold=100):
    img = cv2.imread(str(image_path))
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    score = cv2.Laplacian(gray, cv2.CV_64F).var()

    return score < threshold


# ==========================
# DOWNLOAD IMAGE
# ==========================
def download_image(url, filepath):
    r = requests.get(url, timeout=60)

    if r.status_code == 200:
        with open(filepath, "wb") as f:
            f.write(r.content)
        return True

    return False


# ==========================
# REMOVE BACKGROUND
# ==========================
def remove_bg(input_path, output_path):
    with open(input_path, "rb") as f:
        input_data = f.read()

    output_data = remove(input_data)

    with open(output_path, "wb") as f:
        f.write(output_data)


# ==========================
# DOWNLOAD FROM PEXELS
# ==========================
count = 1

for query in SEARCH_TERMS:

    print(f"\nSearching: {query}")

    response = requests.get(
        "https://api.pexels.com/v1/search",
        headers=HEADERS,
        params={
            "query": query,
            "per_page": PER_QUERY
        },
        timeout=60
    )

    if response.status_code != 200:
        print("Error:", response.text)
        continue

    photos = response.json().get("photos", [])

    for photo in photos:

        # Reject low resolution images
        if photo["width"] < 1200:
            continue

        if photo["height"] < 1200:
            continue

        img_url = photo["src"]["large2x"]

        raw_path = RAW_DIR / f"shoe_{count}.jpg"

        if download_image(img_url, raw_path):

            if is_blurry(raw_path):
                print("Rejected (blurry):", raw_path.name)
                raw_path.unlink(missing_ok=True)
                continue

            final_path = FINAL_DIR / f"shoe_{count}.png"

            try:
                remove_bg(raw_path, final_path)
                print("Saved:", final_path.name)

            except Exception as e:
                print(e)

            count += 1

print("\nDone!")
print("Clean images:", FINAL_DIR.resolve())
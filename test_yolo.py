import cv2
import torch
from pathlib import Path

# --------------------------------------------------
# Paths
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

YOLO_REPO = BASE_DIR / "models" / "ultralytics_yolov5_master"
YOLO_WEIGHTS = YOLO_REPO / "yolov5s.pt"

# --------------------------------------------------
# Load YOLOv5
# --------------------------------------------------

print("Loading YOLOv5...")
print("Repository:", YOLO_REPO)
print("Weights:", YOLO_WEIGHTS)

model = torch.hub.load(
    str(YOLO_REPO),
    "custom",
    path=str(YOLO_WEIGHTS),
    source="local"
)

model.eval()

print("YOLOv5 loaded successfully.")

# --------------------------------------------------
# Open camera
# --------------------------------------------------

cap = cv2.VideoCapture(0)

if not cap.isOpened():
    print("ERROR: Could not open camera.")
    exit()

print("Camera started.")
print("Press Q to quit.")

# --------------------------------------------------
# Detection loop
# --------------------------------------------------

while True:

    ret, frame = cap.read()

    if not ret:
        print("Failed to read camera frame.")
        break

    # YOLOv5 expects RGB input
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    # Run detection
    results = model(rgb, size=640)

    # Get detection results
    detections = results.pandas().xyxy[0]

    # Draw detections
    for _, row in detections.iterrows():

        x1 = int(row["xmin"])
        y1 = int(row["ymin"])
        x2 = int(row["xmax"])
        y2 = int(row["ymax"])

        label = row["name"]
        confidence = float(row["confidence"])

        # Bounding box
        cv2.rectangle(
            frame,
            (x1, y1),
            (x2, y2),
            (0, 255, 0),
            2
        )

        # Label
        text = f"{label} {confidence:.2f}"

        cv2.putText(
            frame,
            text,
            (x1, max(y1 - 10, 20)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 255, 0),
            2
        )

        print(
            f"Object: {label} | "
            f"Confidence: {confidence:.2f} | "
            f"Box: ({x1}, {y1}, {x2}, {y2})"
        )

    # Display
    cv2.imshow("YOLOv5 Module 5 Test", frame)

    # Quit
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

# --------------------------------------------------
# Cleanup
# --------------------------------------------------

cap.release()
cv2.destroyAllWindows()

print("YOLO test stopped.")
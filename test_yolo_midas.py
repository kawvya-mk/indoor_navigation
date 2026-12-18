import cv2
import torch
import numpy as np
from pathlib import Path


# ============================================================
# PATHS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

YOLO_REPO = BASE_DIR / "models" / "ultralytics_yolov5_master"
YOLO_WEIGHTS = YOLO_REPO / "yolov5s.pt"


# ============================================================
# CONFIGURATION
# ============================================================

CONFIDENCE_THRESHOLD = 0.40

YOLO_IMAGE_SIZE = 640

CAMERA_WIDTH = 1280
CAMERA_HEIGHT = 720

WINDOW_NAME = "Module 5 + Module 6 - YOLOv5 + MiDaS"


# ============================================================
# DEVICE
# ============================================================

device = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

print("============================================================")
print("YOLOv5 + MiDaS Combined Obstacle Detection")
print("============================================================")
print("Device:", device)


# ============================================================
# LOAD YOLOv5
# ============================================================

print("\nLoading YOLOv5...")

print("Repository:", YOLO_REPO)

print("Weights:", YOLO_WEIGHTS)


model = torch.hub.load(
    str(YOLO_REPO),
    "custom",
    path=str(YOLO_WEIGHTS),
    source="local"
)

model.to(device)

model.eval()

# YOLO configuration
model.conf = CONFIDENCE_THRESHOLD
model.iou = 0.45
model.max_det = 20

print("YOLOv5 loaded successfully.")


# ============================================================
# LOAD MiDaS
# ============================================================

print("\nLoading MiDaS...")

midas = torch.hub.load(
    "intel-isl/MiDaS",
    "MiDaS_small"
)

midas.to(device)

midas.eval()


# ============================================================
# MiDaS TRANSFORM
# ============================================================

midas_transforms = torch.hub.load(
    "intel-isl/MiDaS",
    "transforms"
)

transform = midas_transforms.small_transform

print("MiDaS loaded successfully.")


# ============================================================
# CAMERA
# ============================================================

cap = cv2.VideoCapture(0)

cap.set(
    cv2.CAP_PROP_FRAME_WIDTH,
    CAMERA_WIDTH
)

cap.set(
    cv2.CAP_PROP_FRAME_HEIGHT,
    CAMERA_HEIGHT
)

if not cap.isOpened():

    print("ERROR: Could not open camera.")

    exit()


print("\nCamera started.")
print("Press Q to quit.")


# ============================================================
# WINDOW
# ============================================================

cv2.namedWindow(
    WINDOW_NAME,
    cv2.WINDOW_NORMAL
)

cv2.resizeWindow(
    WINDOW_NAME,
    1400,
    800
)


# ============================================================
# RELATIVE POSITION
# ============================================================

def get_relative_position(
    x1,
    x2,
    frame_width
):

    object_center = (x1 + x2) / 2

    left_limit = frame_width * 0.30

    right_limit = frame_width * 0.70

    if object_center < left_limit:

        return "LEFT"

    elif object_center > right_limit:

        return "RIGHT"

    else:

        return "CENTER"


# ============================================================
# GET OBJECT DEPTH
# ============================================================

def get_object_depth(
    depth_map,
    x1,
    y1,
    x2,
    y2
):

    height, width = depth_map.shape

    # Keep coordinates inside image
    x1 = max(0, min(x1, width - 1))
    x2 = max(0, min(x2, width))

    y1 = max(0, min(y1, height - 1))
    y2 = max(0, min(y2, height))

    if x2 <= x1 or y2 <= y1:

        return 0.0

    # --------------------------------------------------------
    # Avoid bounding-box edges
    # --------------------------------------------------------

    box_width = x2 - x1
    box_height = y2 - y1

    crop_x1 = int(x1 + box_width * 0.20)
    crop_x2 = int(x2 - box_width * 0.20)

    crop_y1 = int(y1 + box_height * 0.20)
    crop_y2 = int(y2 - box_height * 0.10)

    if crop_x2 <= crop_x1:
        crop_x1 = x1
        crop_x2 = x2

    if crop_y2 <= crop_y1:
        crop_y1 = y1
        crop_y2 = y2

    object_depth = depth_map[
        crop_y1:crop_y2,
        crop_x1:crop_x2
    ]

    if object_depth.size == 0:

        return 0.0

    # --------------------------------------------------------
    # Median is more stable than a single pixel
    # --------------------------------------------------------

    depth_value = float(
        np.median(object_depth)
    )

    return depth_value


# ============================================================
# PROXIMITY CLASSIFICATION
# ============================================================

def classify_proximity(
    depth_value,
    depth_min,
    depth_max
):

    # --------------------------------------------------------
    # MiDaS produces relative/inverse depth.
    #
    # Higher value = generally closer.
    #
    # We normalize the value within the current frame.
    # --------------------------------------------------------

    depth_range = depth_max - depth_min

    if depth_range < 0.0001:

        return "MEDIUM", 0.50

    normalized = (
        depth_value - depth_min
    ) / depth_range

    # --------------------------------------------------------
    # Proximity
    # --------------------------------------------------------

    if normalized >= 0.70:

        proximity = "NEAR"

    elif normalized >= 0.40:

        proximity = "MEDIUM"

    else:

        proximity = "FAR"

    return proximity, normalized


# ============================================================
# MAIN LOOP
# ============================================================

while True:

    # --------------------------------------------------------
    # READ CAMERA
    # --------------------------------------------------------

    ret, frame = cap.read()

    if not ret:

        print("Failed to read camera frame.")

        break


    # --------------------------------------------------------
    # MIRROR CAMERA
    # --------------------------------------------------------

    frame = cv2.flip(
        frame,
        1
    )


    # --------------------------------------------------------
    # FRAME INFORMATION
    # --------------------------------------------------------

    frame_height, frame_width = frame.shape[:2]


    # ========================================================
    # YOLOv5
    # ========================================================

    rgb = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2RGB
    )


    results = model(
        rgb,
        size=YOLO_IMAGE_SIZE
    )


    detections = results.pandas().xyxy[0]


    detections = detections[
        detections["confidence"] >= CONFIDENCE_THRESHOLD
    ]


    # ========================================================
    # MiDaS
    # ========================================================

    input_batch = transform(
        rgb
    ).to(device)


    with torch.no_grad():

        prediction = midas(
            input_batch
        )

        prediction = torch.nn.functional.interpolate(
            prediction.unsqueeze(1),
            size=rgb.shape[:2],
            mode="bicubic",
            align_corners=False
        ).squeeze()


    depth_map = prediction.cpu().numpy()


    # ========================================================
    # DEPTH RANGE
    # ========================================================

    depth_min = float(
        np.percentile(
            depth_map,
            5
        )
    )

    depth_max = float(
        np.percentile(
            depth_map,
            95
        )
    )


    # ========================================================
    # TERMINAL HEADER
    # ========================================================

    print(
        "\n------------------------------------------------------------"
    )

    print(
        "DETECTED OBJECTS"
    )

    print(
        "------------------------------------------------------------"
    )


    # ========================================================
    # PROCESS OBJECTS
    # ========================================================

    for _, row in detections.iterrows():

        # ----------------------------------------------------
        # BOUNDING BOX
        # ----------------------------------------------------

        x1 = int(row["xmin"])
        y1 = int(row["ymin"])
        x2 = int(row["xmax"])
        y2 = int(row["ymax"])


        # ----------------------------------------------------
        # OBJECT
        # ----------------------------------------------------

        label = row["name"]

        confidence = float(
            row["confidence"]
        )


        # ----------------------------------------------------
        # POSITION
        # ----------------------------------------------------

        position = get_relative_position(
            x1,
            x2,
            frame_width
        )


        # ----------------------------------------------------
        # OBJECT DEPTH
        # ----------------------------------------------------

        depth_value = get_object_depth(
            depth_map,
            x1,
            y1,
            x2,
            y2
        )


        # ----------------------------------------------------
        # PROXIMITY
        # ----------------------------------------------------

        proximity, depth_score = classify_proximity(
            depth_value,
            depth_min,
            depth_max
        )


        # ====================================================
        # DRAW BOUNDING BOX
        # ====================================================

        cv2.rectangle(
            frame,
            (x1, y1),
            (x2, y2),
            (0, 255, 0),
            3
        )


        # ====================================================
        # LABEL
        # ====================================================

        text = (
            f"{label} "
            f"{confidence:.2f} "
            f"{position} "
            f"{proximity}"
        )


        # ----------------------------------------------------
        # Make sure text stays visible
        # ----------------------------------------------------

        text_y = max(
            y1 - 12,
            30
        )


        cv2.putText(
            frame,
            text,
            (x1, text_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 0),
            2,
            cv2.LINE_AA
        )


        # ====================================================
        # TERMINAL OUTPUT
        # ====================================================

        print(
            f"Object     : {label}"
        )

        print(
            f"Confidence : {confidence:.2f}"
        )

        print(
            f"Position   : {position}"
        )

        print(
            f"Depth      : {depth_value:.2f}"
        )

        print(
            f"Proximity  : {proximity}"
        )

        print(
            f"DepthScore : {depth_score:.2f}"
        )

        print(
            f"BoundingBox: "
            f"({x1}, {y1}, {x2}, {y2})"
        )

        print(
            "------------------------------------------------------------"
        )


    # ========================================================
    # DEPTH VISUALIZATION
    # ========================================================

    depth_display = cv2.normalize(
        depth_map,
        None,
        0,
        255,
        cv2.NORM_MINMAX
    )

    depth_display = depth_display.astype(
        np.uint8
    )


    depth_colored = cv2.applyColorMap(
        depth_display,
        cv2.COLORMAP_MAGMA
    )


    # ========================================================
    # RESIZE DEPTH VIEW
    # ========================================================

    depth_colored = cv2.resize(
        depth_colored,
        (
            frame_width,
            frame_height
        )
    )


    # ========================================================
    # SIDE-BY-SIDE DISPLAY
    # ========================================================

    combined = np.hstack(
        (
            frame,
            depth_colored
        )
    )


    # ========================================================
    # TITLE
    # ========================================================

    cv2.putText(
        combined,
        "YOLOv5 Detection",
        (30, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.0,
        (0, 255, 0),
        2
    )


    cv2.putText(
        combined,
        "MiDaS Relative Depth",
        (
            frame_width + 30,
            40
        ),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.0,
        (0, 255, 0),
        2
    )


    # ========================================================
    # DISPLAY
    # ========================================================

    cv2.imshow(
        WINDOW_NAME,
        combined
    )


    # ========================================================
    # QUIT
    # ========================================================

    key = cv2.waitKey(1) & 0xFF

    if key == ord("q"):

        break


# ============================================================
# CLEANUP
# ============================================================

cap.release()

cv2.destroyAllWindows()

print(
    "\nYOLOv5 + MiDaS detection stopped."
)
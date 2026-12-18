import cv2
import torch
import numpy as np
from pathlib import Path


# ============================================================
# PATHS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

# ============================================================
# DEVICE
# ============================================================

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

print("=" * 60)
print("MiDaS Distance Calibration")
print("=" * 60)

print("Device:", DEVICE)


# ============================================================
# LOAD MiDaS
# ============================================================

print("\nLoading MiDaS...")

midas = torch.hub.load(
    "intel-isl/MiDaS",
    "MiDaS_small"
)

midas.to(DEVICE)
midas.eval()


# ============================================================
# TRANSFORM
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
    1280
)

cap.set(
    cv2.CAP_PROP_FRAME_HEIGHT,
    720
)

if not cap.isOpened():

    print("ERROR: Could not open camera.")
    exit()


print("\nCamera started.")


# ============================================================
# WINDOW
# ============================================================

WINDOW_NAME = "MiDaS Calibration"

cv2.namedWindow(
    WINDOW_NAME,
    cv2.WINDOW_NORMAL
)

cv2.resizeWindow(
    WINDOW_NAME,
    1200,
    800
)


# ============================================================
# INSTRUCTIONS
# ============================================================

print()
print("CALIBRATION PROCEDURE")
print("------------------------------------------------------------")
print("Place ONE object in front of the camera.")
print()
print("Use known distances:")
print()
print("1.0 meter")
print("2.0 meters")
print("3.0 meters")
print("4.0 meters")
print()
print("At each distance:")
print("Press the corresponding number:")
print()
print("1 -> object is 1 meter away")
print("2 -> object is 2 meters away")
print("3 -> object is 3 meters away")
print("4 -> object is 4 meters away")
print()
print("Press Q to quit.")
print("------------------------------------------------------------")


# ============================================================
# DEPTH EXTRACTION
# ============================================================

def get_center_depth(depth_map):

    height, width = depth_map.shape

    # Use central region
    cx1 = int(width * 0.40)
    cx2 = int(width * 0.60)

    cy1 = int(height * 0.30)
    cy2 = int(height * 0.70)

    region = depth_map[
        cy1:cy2,
        cx1:cx2
    ]

    values = region.flatten()

    values = values[
        np.isfinite(values)
    ]

    if len(values) == 0:

        return None

    return float(
        np.median(values)
    )


# ============================================================
# CALIBRATION DATA
# ============================================================

calibration_data = []


# ============================================================
# MAIN LOOP
# ============================================================

while True:

    ret, frame = cap.read()

    if not ret:

        print("Failed to read camera frame.")

        break


    # Mirror camera
    frame = cv2.flip(
        frame,
        1
    )


    # --------------------------------------------------------
    # RGB
    # --------------------------------------------------------

    rgb = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2RGB
    )


    # --------------------------------------------------------
    # MiDaS
    # --------------------------------------------------------

    input_batch = transform(
        rgb
    ).to(DEVICE)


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


    # --------------------------------------------------------
    # CENTER DEPTH
    # --------------------------------------------------------

    center_depth = get_center_depth(
        depth_map
    )


    # --------------------------------------------------------
    # DISPLAY
    # --------------------------------------------------------

    if center_depth is not None:

        text = (
            f"Center Relative Depth: "
            f"{center_depth:.2f}"
        )

        cv2.putText(
            frame,
            text,
            (30, 50),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.9,
            (0, 255, 0),
            2,
            cv2.LINE_AA
        )


    cv2.putText(
        frame,
        "1=1m   2=2m   3=3m   4=4m   Q=quit",
        (30, 90),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.75,
        (0, 255, 255),
        2,
        cv2.LINE_AA
    )


    cv2.imshow(
        WINDOW_NAME,
        frame
    )


    # --------------------------------------------------------
    # KEY
    # --------------------------------------------------------

    key = cv2.waitKey(1) & 0xFF


    # --------------------------------------------------------
    # RECORD 1 METRE
    # --------------------------------------------------------

    if key == ord("1"):

        if center_depth is not None:

            calibration_data.append(
                (1.0, center_depth)
            )

            print(
                f"1.0 m -> MiDaS depth = "
                f"{center_depth:.2f}"
            )


    # --------------------------------------------------------
    # RECORD 2 METRES
    # --------------------------------------------------------

    elif key == ord("2"):

        if center_depth is not None:

            calibration_data.append(
                (2.0, center_depth)
            )

            print(
                f"2.0 m -> MiDaS depth = "
                f"{center_depth:.2f}"
            )


    # --------------------------------------------------------
    # RECORD 3 METRES
    # --------------------------------------------------------

    elif key == ord("3"):

        if center_depth is not None:

            calibration_data.append(
                (3.0, center_depth)
            )

            print(
                f"3.0 m -> MiDaS depth = "
                f"{center_depth:.2f}"
            )


    # --------------------------------------------------------
    # RECORD 4 METRES
    # --------------------------------------------------------

    elif key == ord("4"):

        if center_depth is not None:

            calibration_data.append(
                (4.0, center_depth)
            )

            print(
                f"4.0 m -> MiDaS depth = "
                f"{center_depth:.2f}"
            )


    # --------------------------------------------------------
    # QUIT
    # --------------------------------------------------------

    elif key == ord("q"):

        break


# ============================================================
# CLEANUP
# ============================================================

cap.release()

cv2.destroyAllWindows()


# ============================================================
# PRINT CALIBRATION DATA
# ============================================================

print()
print("=" * 60)
print("CALIBRATION RESULTS")
print("=" * 60)

if len(calibration_data) == 0:

    print("No calibration data collected.")

else:

    for distance, depth in calibration_data:

        print(
            f"Distance: {distance:.2f} m"
            f"   MiDaS Depth: {depth:.2f}"
        )


# ============================================================
# FIT LINE
# ============================================================

if len(calibration_data) >= 2:

    distances = np.array(
        [
            x[0]
            for x in calibration_data
        ]
    )

    depths = np.array(
        [
            x[1]
            for x in calibration_data
        ]
    )


    # Linear approximation
    coefficients = np.polyfit(
        depths,
        distances,
        1
    )

    a = coefficients[0]
    b = coefficients[1]


    print()
    print("Calibration equation:")
    print(
        f"Distance = {a:.6f} * Depth + {b:.6f}"
    )


    print()
    print("Use this equation in Module 6.")


else:

    print()
    print(
        "Collect at least TWO known distances "
        "before fitting calibration."
    )


print()
print("Calibration finished.")
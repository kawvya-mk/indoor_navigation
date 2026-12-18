import cv2
import torch
import numpy as np


# ============================================================
# CONFIGURATION
# ============================================================

WINDOW_NAME = "Module 6 - MiDaS Depth Estimation"

CAMERA_WIDTH = 1280
CAMERA_HEIGHT = 720


# ============================================================
# DEVICE
# ============================================================

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

print("============================================================")
print("MiDaS Depth Estimation Test")
print("============================================================")
print("Device:", device)


# ============================================================
# LOAD MiDaS
# ============================================================

print("\nLoading MiDaS model...")

midas = torch.hub.load(
    "intel-isl/MiDaS",
    "MiDaS_small"
)

midas.to(device)
midas.eval()

print("MiDaS model loaded successfully.")


# ============================================================
# LOAD MiDaS TRANSFORMS
# ============================================================

midas_transforms = torch.hub.load(
    "intel-isl/MiDaS",
    "transforms"
)

transform = midas_transforms.small_transform

print("MiDaS transform loaded successfully.")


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

print("Camera started.")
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
    1200,
    800
)


# ============================================================
# DEPTH NORMALIZATION
# ============================================================

def normalize_depth(depth):

    depth = cv2.normalize(
        depth,
        None,
        0,
        255,
        cv2.NORM_MINMAX
    )

    depth = depth.astype(np.uint8)

    return depth


# ============================================================
# MAIN LOOP
# ============================================================

while True:

    # --------------------------------------------------------
    # READ FRAME
    # --------------------------------------------------------

    ret, frame = cap.read()

    if not ret:

        print("Failed to read camera frame.")
        break


    # --------------------------------------------------------
    # MIRROR FRAME
    # --------------------------------------------------------

    frame = cv2.flip(frame, 1)


    # --------------------------------------------------------
    # CONVERT BGR → RGB
    # --------------------------------------------------------

    rgb = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2RGB
    )


    # --------------------------------------------------------
    # PREPARE IMAGE FOR MiDaS
    # --------------------------------------------------------

    input_batch = transform(rgb).to(device)


    # --------------------------------------------------------
    # RUN MiDaS
    # --------------------------------------------------------

    with torch.no_grad():

        prediction = midas(input_batch)


        # Resize depth map to camera resolution

        prediction = torch.nn.functional.interpolate(
            prediction.unsqueeze(1),
            size=rgb.shape[:2],
            mode="bicubic",
            align_corners=False
        ).squeeze()


    # --------------------------------------------------------
    # CONVERT TO NUMPY
    # --------------------------------------------------------

    depth = prediction.cpu().numpy()


    # --------------------------------------------------------
    # NORMALIZE DEPTH
    # --------------------------------------------------------

    depth_normalized = normalize_depth(depth)


    # --------------------------------------------------------
    # CREATE DEPTH VISUALIZATION
    # --------------------------------------------------------

    depth_colored = cv2.applyColorMap(
        depth_normalized,
        cv2.COLORMAP_MAGMA
    )


    # --------------------------------------------------------
    # DISPLAY ORIGINAL CAMERA
    # --------------------------------------------------------

    display_frame = frame.copy()


    # --------------------------------------------------------
    # DISPLAY DEPTH INFORMATION
    # --------------------------------------------------------

    frame_height, frame_width = frame.shape[:2]

    center_x = frame_width // 2
    center_y = frame_height // 2

    center_depth = depth[center_y, center_x]


    # --------------------------------------------------------
    # SHOW CENTER DEPTH VALUE
    # --------------------------------------------------------

    cv2.circle(
        display_frame,
        (center_x, center_y),
        8,
        (0, 255, 0),
        -1
    )

    cv2.putText(
        display_frame,
        f"Depth value: {center_depth:.2f}",
        (30, 45),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.0,
        (0, 255, 0),
        2
    )


    # --------------------------------------------------------
    # SHOW ORIGINAL + DEPTH SIDE BY SIDE
    # --------------------------------------------------------

    combined = np.hstack(
        (
            display_frame,
            depth_colored
        )
    )


    # --------------------------------------------------------
    # DISPLAY
    # --------------------------------------------------------

    cv2.imshow(
        WINDOW_NAME,
        combined
    )


    # --------------------------------------------------------
    # TERMINAL OUTPUT
    # --------------------------------------------------------

    print(
        f"\rCenter depth value: {center_depth:.4f}",
        end=""
    )


    # --------------------------------------------------------
    # QUIT
    # --------------------------------------------------------

    key = cv2.waitKey(1) & 0xFF

    if key == ord("q"):

        break


# ============================================================
# CLEANUP
# ============================================================

cap.release()

cv2.destroyAllWindows()

print("\n")
print("MiDaS depth estimation stopped.")
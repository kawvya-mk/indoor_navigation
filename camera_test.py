import cv2

for i in range(4):
    cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
    if cap.isOpened():
        ok, frame = cap.read()
        if ok:
            print(f"Camera {i} works, size: {frame.shape[1]}x{frame.shape[0]}")
            cv2.imshow(f"Camera {i} - press any key", frame)
            cv2.waitKey(0)
            cv2.destroyAllWindows()
    cap.release()
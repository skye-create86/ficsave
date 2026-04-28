import os
import cv2


def frames_from_images(image_paths: list) -> list:
    """Photo posts are already individual images — return them all (each slide = one fic)."""
    return image_paths


def extract_frames(video_path: str, output_dir: str, max_frames: int = 20) -> list:
    """Extract evenly-spaced frames from a video. Returns list of saved file paths."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return []

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30

    if total_frames <= 0:
        cap.release()
        return []

    # Sample evenly across the video, capped at max_frames
    step = max(1, total_frames // max_frames)
    indices = list(range(0, total_frames, step))[:max_frames]

    frame_paths = []
    for idx in indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if not ret:
            continue
        path = os.path.join(output_dir, f'frame_{idx:06d}.jpg')
        cv2.imwrite(path, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        frame_paths.append(path)

    cap.release()
    return frame_paths

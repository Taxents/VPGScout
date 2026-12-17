"""Export the optional native replay preview while the source frame is already decoded."""
import cv2


def save_preview(folder,index,frame):
    height,width=frame.shape[:2]
    filename=f'f_{index:04d}.jpg'
    small=cv2.resize(frame,(640,360),interpolation=cv2.INTER_AREA)
    if not cv2.imwrite(str(folder/filename),small,[int(cv2.IMWRITE_JPEG_QUALITY),80]):
        raise OSError('Could not write replay preview')
    return filename,width,height


def frames_for_review(frames,world,folder,progress):
    """Yield live frames to the HUD pass. Keep preview clock and dimensions for overlay export."""
    if len(frames)!=len(world):raise ValueError('Mismatched preview timeline')
    for i,wf in enumerate(world):
        if i%100==0:progress(i)
        if not wf.is_live and folder is None:continue
        frame=frames[i]
        preview=save_preview(folder,i,frame) if folder is not None else None
        yield i,wf,frame,preview

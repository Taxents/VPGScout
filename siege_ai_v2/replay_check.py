"""Reproducible CPU scoreboard baseline, without copying source footage."""
from .baseline import ROOT,LAB,digest,now,save,read
import cv2,time,os
from .coverage import board_position, read_board, score_digits, score_changes, assess
from rapidocr_onnxruntime import RapidOCR

def run(paths,mid=1653934):
    cv2.setNumThreads(1)
    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
    start=time.monotonic()
    c=read()
    fixture=dict(c.execute("select match_id,home_team,away_team,home_score,away_score,kickoff_utc,league_slug from fixtures where match_id=?",(mid,)).fetchone())
    c.close()
    samples,scores,files=[],[],[]
    offset=live=0.
    for path in paths:
        cap=cv2.VideoCapture(str(path))
        fps=cap.get(5)
        step=round(fps*3.2)
        count=int(cap.get(7))
        anchors=[]
        for i in range(0,count,step):
            ok,frame=cap.read()
            if not ok:break
            t=round(offset+i/fps,3)
            img=cv2.resize(frame,(1280,720),interpolation=cv2.INTER_AREA)
            img=cv2.imdecode(cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,93])[1],cv2.IMREAD_COLOR)
            board=board_position(img)
            if board:live+=min(step,count-i)/fps
            r=read_board(board,ocr)
            if r:
                samples.append((t,*r))
                score=score_digits(board,ocr)
                if score is not None:scores.append((t,score))
                anchors.append([round(i/fps,3),*r,score])
            for _ in range(step-1):
                if not cap.grab():break
        cap.release()
        files.append(dict(path=str(path.relative_to(ROOT)),sha256=digest(path),duration=count/fps,
                          fps=fps,frames=count,offset_s=offset,anchors=anchors))
        offset+=count/fps
    changes,score=score_changes(scores)
    cov=assess(samples,fixture['home_team'],fixture['away_team'],live)
    report=dict(utc=now(),fixture=fixture,split='development',files=files,changes=changes,
                score=score,coverage=cov,elapsed_s=round(time.monotonic()-start,2))
    LAB.mkdir(exist_ok=True)
    save(LAB/f'fixture-{mid}.json',report)
    print(cov,changes,score,report['elapsed_s'])
    if score!=f"{fixture['home_score']}-{fixture['away_score']}" or not cov['verified']:
        raise SystemExit('Fixture check failed')

if __name__=='__main__':
    run(sorted((ROOT/'ACG-DP video clips').glob('*-half.mp4')))

w.match_id=q.match_id AND w.vod_id=q.vod_id AND w.score=q.score_str
    AND w.end_s>w.start_s AND w.start_s>=0 AND CASE WHEN json_valid(w.evidence) THEN
        json_extract(w.evidence,'$.mid')=q.match_id
        AND json_extract(w.evidence,'$.vod')=w.vod_id
        AND json_extract(w.evidence,'$.window.start')=w.start_s
        AND json_extract(w.evidence,'$.window.end')=w.end_s
        AND json_extract(w.evidence,'$.window.tags[0]')=w.home_tag
        AND json_extract(w.evidence,'$.window.tags[1]')=w.away_tag
        AND json_extract(w.evidence,'$.window.score')=w.score
        AND json_extract(w.evidence,'$.window.missing')='[]'
        AND json_extract(w.evidence,'$.revision.league_slug')=q.league_slug
        AND json_extract(w.evidence,'$.revision.kickoff_utc')=q.kickoff_utc
        AND json_extract(w.evidence,'$.revision.home_team')=q.home_team
        AND json_extract(w.evidence,'$.revision.away_team')=q.away_team
        AND json_extract(w.evidence,'$.revision.home_score')||'-'||json_extract(w.evidence,'$.revision.away_score')=q.score_str
    ELSE 0 END
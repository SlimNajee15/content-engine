"""Propose a session label locally (no AI, nothing leaves the laptop).

The label is a starting point: date + the session's most frequent meaningful words.
A human confirms or edits it in sessions.xlsx. Confirmed sessions are never touched.
A cloud strategy model can propose better labels later for cloud_ok sessions.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime

STOP = set("""a about above after again all also am an and any are aren't as at be because been
before being below between both but by can can't cause could couldn't did didn't do does doesn't
doing don't down during each few for from further gonna gotta got had hadn't has hasn't have
haven't having he he'd he'll he's her here here's hers herself him himself his how how's i i'd
i'll i'm i've if in into is isn't it it's its itself just know let let's like lot man me more
most mustn't my myself no nor not now of off oh okay ok on once one only or other ought our ours
ourselves out over own really right same say said see she she'd she'll she's should shouldn't so
some such than that that's the their theirs them themselves then there there's these they they'd
they'll they're they've thing things think this those through to too um uh under until up us
very wanna was wasn't way we we'd we'll we're we've well were weren't what what's when when's
where where's which while who who's whom why why's will with won't would wouldn't yeah yes yo
you you'd you'll you're you've your yours yourself yourselves go going get gets come want need
mean bro y'all ain't nah gotta stuff kind sort actually literally basically even still back
make made take look good great cool little big new old two three time day today something
anything everything nothing somebody people guy guys""".split())


def propose(con) -> int:
    n = 0
    for s in con.execute("SELECT id, start_time FROM sessions WHERE confirmed IS NOT 1"):
        words = Counter()
        for (w,) in con.execute(
                "SELECT lower(word) FROM words JOIN files ON files.id = words.file_id "
                "WHERE files.session_id = ?", (s["id"],)):
            w = re.sub(r"[^a-z']", "", w).strip("'")
            if len(w) >= 4 and w not in STOP:
                words[w] += 1
        day = datetime.fromisoformat(s["start_time"]).strftime("%a %b %d")
        top = [w for w, c in words.most_common(4) if c >= 2]
        label = f"{day}: {', '.join(top)}" if top else f"{day}: (no speech yet)"
        con.execute("UPDATE sessions SET proposed_label=? WHERE id=?", (label, s["id"]))
        n += 1
    con.commit()
    return n

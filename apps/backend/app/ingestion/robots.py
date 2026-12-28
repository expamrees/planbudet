"""Small conservative robots matcher: groups, longest rule, *, $, delay.

Unknown/unavailable robots is never interpreted as permission. Fetching policy
and applying policy are separate to make all decisions testable.
"""
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

BOT = "PetersburgCultureBot"
USER_AGENT = BOT + "/0.1 (local cultural metadata collector)"


@dataclass(frozen=True)
class RobotsDecision:
    allowed: bool
    delay: float = 10.0


def evaluate_robots(body: str, url: str) -> RobotsDecision:
    groups = []
    agents, rules, delays = [], [], []
    started_rules = False
    def finish():
        if agents: groups.append((list(agents),list(rules),list(delays)))
    for line in body.splitlines():
        line = line.split("#",1)[0].strip()
        if not line or ":" not in line:
            continue
        key,value = (part.strip() for part in line.split(":",1))
        key=key.lower()
        if key=="user-agent":
            if started_rules:
                finish(); agents=[]; rules=[]; delays=[]; started_rules=False
            agents.append(value.lower())
        elif agents:
            started_rules=True
            if key in {"allow","disallow"} and value:
                rules.append((key,value))
            elif key=="crawl-delay":
                try:
                    delay=float(value)
                    if not 0 <= delay <= 86400: return RobotsDecision(False)
                    delays.append(delay)
                except ValueError: return RobotsDecision(False)
            elif key=="request-rate":
                try:
                    count,seconds=(float(x) for x in value.split("/"))
                    if count<=0 or seconds<=0: return RobotsDecision(False)
                    delays.append(seconds/count)
                except (ValueError,ZeroDivisionError):return RobotsDecision(False)
    finish()
    scored=[]
    for agents,rules,delays in groups:
        score=max((0 if a=="*" else len(a) for a in agents if a=="*" or a in BOT.lower()),default=-1)
        if score>=0:scored.append((score,rules,delays))
    if not scored:return RobotsDecision(True)
    score=max(x[0] for x in scored)
    path=urlsplit(url).path or "/"
    if urlsplit(url).query:path+="?"+urlsplit(url).query
    matches=[]; delays=[10.0]
    for group_score,rules,group_delays in scored:
        if group_score!=score:continue
        delays.extend(group_delays)
        for kind,rule in rules:
            terminal=rule.endswith("$")
            pattern=re.escape(rule[:-1] if terminal else rule).replace(r"\*", ".*")
            if re.match("^"+pattern+("$" if terminal else ""),path):
                matches.append((len(rule.replace("*","").rstrip("$")), kind=="allow"))
    return RobotsDecision(max(matches)[1] if matches else True,max(delays))

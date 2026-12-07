# Adapted from tin-computer/tin workflow_packages/organic.site_architecture/architecture.py @3313c10 (Apache-2.0). Modified: graph from local crawl links.
from urllib.parse import urljoin

from bs4 import BeautifulSoup


def analyze(pages, home):
    graph = {p["url"]: [] for p in pages}
    for p in pages:
        soup = BeautifulSoup(p.get("html", ""), "html.parser")
        graph[p["url"]] = [
            urljoin(p["url"], a["href"])
            for a in soup.select("a[href]")
            if urljoin(p["url"], a["href"]) in graph
        ]
    inbound = {u: 0 for u in graph}
    for targets in graph.values():
        for t in targets:
            inbound[t] += 1
    # The crawler keys the root with a trailing slash; match home to that form.
    home = next((u for u in graph if u.rstrip("/") == str(home).rstrip("/")), home)
    depth = {home: 0}
    queue = [home]
    while queue:
        u = queue.pop(0)
        for v in graph.get(u, []):
            if v not in depth:
                depth[v] = depth[u] + 1
                queue.append(v)
    return {
        "orphan_pages": [u for u, n in inbound.items() if not n and u != home],
        "few_inbound": [u for u, n in inbound.items() if n <= 1],
        "depth": depth,
        "hub_pages": sorted(graph, key=lambda u: len(graph[u]), reverse=True)[:10],
    }

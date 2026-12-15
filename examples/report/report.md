---
title: "Render latency after the cache change"
---

# What changed

**The fastpath.** Since the 03-14 build, pages go through fastpath before the origin. The p95 latency fell from 410 ms to 120 ms on the staging cluster.

**Cold start.** The first request after a deploy still takes about 2 s, because the warm pool is empty.

# Model

The response time is $T(n,k)=k/\lambda+n/\mu$ for $n$ queued requests, with $\lambda$ and $\mu$ written as $\lambda=(\mu,2)$ in the load test. We set nbins to 64 for the histograms and the SLO stays at 200 ms.

![Latency per request. The loop feeds the renderer, which trains the cache and sends pages on.](latency.png)

# Next

We keep the 03-14 build until the 04-02 review.

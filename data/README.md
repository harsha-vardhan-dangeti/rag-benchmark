# Demo data

## `k8s-docs/`

189 Markdown pages from the **Concepts** section of the Kubernetes documentation
(`content/en/docs/concepts` in [kubernetes/website](https://github.com/kubernetes/website), commit `81c1bdff`).

Copyright © The Kubernetes Authors. Licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
The files are unchanged; the parser strips Hugo shortcodes and front matter when it reads them. Each page's
published version is at `https://kubernetes.io/docs/<path without .md>/`.

## `k8s_testset.json`

The exam for the demo: 81 questions, each with a reference answer, the exact sentence in the source page that
answers it (`evidence`), and whether it is in the 20-question CI subset.

How it was made, so you know how far to trust it:

1. An LLM (`claude-opus-5-5`) drafted the questions from the pages above.
2. `make validate` checks that every evidence quote appears in its source page. All 81 pass.
3. **No person has reviewed the questions yet.** `make demo` imports them as *needs review*. Approve, fix or
   delete each one on the review screen, then freeze the set, before you trust the scores.

The test set is released under the same CC BY 4.0 licence as the pages it was written from.

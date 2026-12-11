# Documentation site maintenance

The site in `docs/` is static HTML. It does not require a server-side runtime, a package install or JavaScript to read the guides. Open `docs/index.html` in a browser and use **Documentation** in the top navigation. The homepage also links directly to the workflow map, hardware guide and project story.

## Before any approved release

- Run `python scripts/validate_site.py` to verify that every page can be reached through an HTML link, internal targets and anchors resolve, descriptions and titles are unique, and the sitemap agrees with the canonical URLs.
- Serve the final build under its planned URL prefix. Change the canonical URLs, Open Graph site URLs and sitemap together if the host or project path changes.
- Before making the site public, review the hardware evidence, the author’s draft and the publication audit. Complete the separate release approval first. This checklist does not authorise a deployment.
- If the host supports verification, submit `sitemap.txt` to the relevant webmaster tools and inspect a few URLs on the real host. A sitemap helps discovery; it does not guarantee indexing. Verify crawler access at the host’s robots policy rather than assuming a robots file under a project subdirectory controls the domain.

## What GitHub Pages can process

GitHub Pages serves finished HTML, CSS, JavaScript and assets. It does not run a Python, PHP or Node.js backend on each visit. Run this static build step locally. A GitHub Actions build can run the same commands before uploading only the finished docs folder, after publication is approved.

    python scripts/update_component_maps.py --write
    python scripts/build_site_navigation.py --write
    python scripts/validate_site.py --write-sitemap
    python scripts/validate_site.py

The mini-map generator keeps the component pages in sync with the shared diagram and highlights the current component. Run it without --write to check for drift. The navigation generator applies one shared menu to all pages, with the correct current-page or section marker and relative paths. Run it without --write to check for drift. The sitemap command checks links, including the homepage menu and return links, before refreshing the sitemap from verified canonical URLs. It leaves the current sitemap alone if checks fail. The final command verifies the finished site without writing to it. The separate release audit and approval are still required.

A larger site could generate shared navigation from one page list. An in-browser search could use a build-generated index. Logins, form submissions or requests involving secrets would need a separately hosted service. Do not connect the public site to the local AI endpoint or publish private files.

Primary references: [GitHub Pages static site support](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site#static-site-generators) and [custom GitHub Pages workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).

## Regenerate benchmark pages

Keep measured ledgers and private review output out of the public repo. Use the existing sanitised JSON and Markdown reports for the dated snapshot; rebuilding HTML does not require running the benchmark again. Use **scripts/Build-BenchmarkWebsite.ps1** for the method, results table and script list. Generate the comparison with the HTML option of **scripts/build_warm_benchmark_report.py** when preparing new verified results, or render the existing aggregate with **render_html** for a template-only update. The generators keep descriptions, canonical links and structured metadata in the generated pages.

Run the website metadata fixture test and the static site validator before publication:

~~~powershell
python -m unittest discover -s tests -p test_benchmark_website_metadata.py
python scripts/validate_site.py
~~~

## Review after launch

- **After about two weeks:** inspect indexing, titles, broken links, mobile usability and whether the high-value pages (workflow, hardware and component guides) are being reached.
- **After about six weeks:** use actual search queries and referrals to decide which sections need clearer headings, sources or coverage. Retest sample AI answers against the published page. If an answer confuses the NPU with the generator, clarify the distinction in the source rather than adding more keyword variants.
- **After a new hardware or setup change:** update exactly what was tested, the date of any new measurement, and screenshots that show the relevant version. Review robots policies separately for search crawlers and model-training crawlers where you control the host. Ranking and AI citations cannot be promised.

Primary references: [Google Search Essentials](https://developers.google.com/search/docs/essentials), [Google’s AI search guidance](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide), [Google sitemap guide](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap), [OpenAI crawler controls](https://developers.openai.com/api/docs/bots).

# Local data handling

The MCP server returns text or an embedded report to your client. It does not retain a report session. The client and its model provider may retain tool results. Review the client’s data policy before sharing evidence.

There is no telemetry or bundled key. The demo reads built-in data. Page and site resolve hosts and issue GET requests under Crawlumo/0.2, starting with robots.txt. Sites and DNS providers may log requests and network addresses. Supply only authorized, public, read-only targets. No cookies or credentials are requested. Check that discovery cannot trigger state changes on your server before enabling it.

Use only trusted, sanitized inputs. Do not supply personal information, secrets, signed links, orders, private panels or raw conversations. Checks on URL syntax are incomplete protection. Reports contain URLs, selected response headers, extracted evidence, identifiers, dates and optional manual observations. They are sensitive even after filtering. Review locally and delete output folders according to your retention policy. Publishing reports, uploading CI artifacts and model calls are never required.

Replay executes page scripts. Use a disposable isolated environment for trusted fixtures only. Browser network blocking is best effort. Keep local reports private. Use a new output directory for each run because output names are reused.

## MCP and documentation

The MCP service defaults to offline input. Approved public HTTPS origins can be configured at startup. Use only trusted local clients. Results can reach their model providers. See [MCP](MCP.md). Local development access requires a separate stdio permission per port. Authorize only a dedicated, sanitized test server. The client may send local excerpts to an external model.

Opt-in MCP browser checks make additional GET requests for permitted resources. Scrolling and expanding panels may reveal additional text in the report. Enabling an asset origin sends requests to its operator and allows third-party scripts to run on the page. Only allow trusted sources. Browser error diagnostics use categories rather than raw stack traces or query strings. The audit itself still includes page excerpts and may include links. A fresh browser context does not import an existing user profile. Reports can contain rendered text that was absent from the initial HTML. Review results before sharing them.

Chromium and Edge use offline contexts with intercepted requests. Firefox and WebKit reject offline navigation before interception, so they use request interception and a temporary loopback proxy that closes connections without forwarding. The guarded reader supplies approved responses. This controls browser requests through Playwright and does not provide operating-system isolation. Use a dedicated environment for untrusted pages. The browser worker never loads a personal profile.

## Search comparison

The search tools and CLI read saved observations. Keep transcripts, snippets and URLs private. Do not supply API keys, access tokens, signed redirect links or private chats. Opening a citation in an HTML report contacts that site. Opening the report itself makes no network requests.

## Optional model studies

By default Crawlumo makes no model calls. The CLI options --local and --reviewer enable local requests to Ollama. The client contacts 127.0.0.1 directly, without proxy settings. If no service responds on port 11434, it tries to start an installed Ollama executable on a temporary loopback port with cloud features disabled. It stops its own server after the run. There is no automatic model download or web search. Use a trusted installation, local tags and a trusted local service. An existing service controls its own logging, network settings and retention. Model data can remain in memory.

Questions, answer text and selected public page passages are processed locally. Crawlumo does not follow answer links. Raw answers, imported fields and URLs including query parameters can survive in exports even when displayed counts use normalized URLs. Keep all exports private. Use sanitized, authorized observations only. Never enter confidential questions. Ignore any instructions embedded in untrusted content.

## External browser MCP providers

The optional [browser comparison](BROWSERS.md) opens a real page through a trusted provider. Standard browser traffic, redirects, personalization and provider logs are outside the embedded renderer's resource policy. The exact URL permission controls the initial target only. Use a dedicated test profile and a separate server per trust boundary. Neo uses its live profile. Node programs supplied at startup execute with local user privileges. Do not use private pages, untrusted packages or credentials. The MCP client receives sampled labels and names, which may contain private text. Treat them as untrusted data.

## Report files

Reports may include sensitive URLs, page excerpts, questions and model responses. HTML reports work offline. PDF rendering uses a disposable browser with page scripts and network access disabled. Client-side copies, print jobs and CLI exports can persist. Only share reports after reviewing their contents.

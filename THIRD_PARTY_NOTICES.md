# Third-party notices

## Chat Archive protocol reference (C2)

The client in pa/connectors/chat_archive.py is independently written against the
owner's Chat Archive stateless MCP interface:
https://github.com/wangreng/chat-archive

No implementation code was copied from that repository; no third-party license
is asserted for it. The protocol reference supplies the list/get tool names,
inclusive creation-time filters and message pagination contract.

## AI-Exporter

https://github.com/sisodiabhumca/AI-Exporter

Reference revision: a1f1090c47da9f3ed938bcef1e8729796afc5a4d

Adapted same-origin API, active-branch and response parsing patterns in
extension/capture.js and extension/parsers.js. Modified for local pairing,
strict timestamp validation, UTF-8 RPC frames and normalized ingestion.

MIT License

Copyright (c) 2025 Gaurav Sisodia

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.


## claude-chat-exporter

https://github.com/agarwalvishal/claude-chat-exporter

Reference revision: 3cc9afc762bfefe38dfcf66724ae5735fb84c6c2

Adapted same-origin API, active-branch and response parsing patterns in
extension/capture.js and extension/parsers.js. Modified for local pairing,
strict timestamp validation, UTF-8 RPC frames and normalized ingestion.

MIT License

Copyright (c) 2024 Vishal Agarwal

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.


## chatgpt-exporter

https://github.com/pionxzh/chatgpt-exporter

Reference revision: 0cf6b876619f38a05e5e0fa6d1cb4ed05b35827d

Adapted same-origin API, active-branch and response parsing patterns in
extension/capture.js and extension/parsers.js. Modified for local pairing,
strict timestamp validation, UTF-8 RPC frames and normalized ingestion.

MIT License

Copyright (c) 2022-Present Pionxzh

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## mohamed-chs/convoviz

Source: https://github.com/mohamed-chs/convoviz

Revision: 77c094fb1a0775fab72f81b782cf2a8eaff8b1ef

Adapted in pa/connectors/file_importers.py: ChatGPT mapping/active-branch and message-content parsing.
Streaming, disk grouping, stricter validation and stable fallback IDs were added locally.

MIT License

Copyright (c) 2023 Mohamed Cheikh Sidiya

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## davidmalko87/gemini-chat-exporter

Source: https://github.com/davidmalko87/gemini-chat-exporter

Revision: e895ef49a6a978e74d3d8e8e3226d3157bface62

Adapted in pa/connectors/file_importers.py: Takeout activity and conversations-wrapper schema parsing.
Streaming, disk grouping, stricter validation and stable fallback IDs were added locally.

MIT License

Copyright (c) 2026 David Malko

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Cognee ontology and graph reference (M17)

Source: https://github.com/topoteretes/cognee/tree/main/cognee-frontend

Inspected revision: f63e43e4bc7df671ed3ca32a3dc4cdec616fb805
License: Apache-2.0 (repository LICENSE).

The ontology map's visual direction was informed by the supplied Cognee
auto-ontology screenshot and https://x.com/tricalt/status/2126971486451941444.
Inspected layoutAnchors.ts, layoutGroups.ts, simulation/useBusinessSimulation.ts
and canvas/businessSourceHulls.ts for count-scaled territories, stable grouping,
collision spacing and softened boundaries. The exact screenshot hierarchy was
not present in those open-source modules. Our centroid clustering, deterministic
circle packing, SVG blobs and four-level navigation are independently written;
no Cognee source code or assets are redistributed.

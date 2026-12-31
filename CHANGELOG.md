# Changelog

Rendered by CI and committed back at the end of a release -- do not edit by
hand. Release notes also appear on the GitHub Releases page, one per tag.

## [0.1.24](https://github.com/hyperi-io/merrow/compare/v0.1.23...v0.1.24) (2026-12-31)

### Bug Fixes

* **licensing:** ship NOTICE and the Carbon icons' licence ([663785d](https://github.com/hyperi-io/merrow/commit/663785d3607da122f77a33fc8e5afa5c3e4de615))

## [0.1.23](https://github.com/hyperi-io/merrow/compare/v0.1.22...v0.1.23) (2026-12-29)

### Bug Fixes

* **docs:** ask uv for Python 3.15 in the install guide ([6f8a846](https://github.com/hyperi-io/merrow/commit/6f8a84603651cf8df1c16a7973eb3c934dc868b4))
* **sources:** re-pin the Carbon and Tabler icons ([490b6ee](https://github.com/hyperi-io/merrow/commit/490b6ee76d7c7774295aa693dfb85cb001ac630a))
* **sources:** retry a publisher that answers 429 or 503 ([6438a21](https://github.com/hyperi-io/merrow/commit/6438a21b926fb17504b28a717c587547a6d82556))

## [0.1.22](https://github.com/hyperi-io/merrow/compare/v0.1.21...v0.1.22) (2026-12-23)

### Bug Fixes

* **clip:** wait for a clip's setup before recording it ([97a24a1](https://github.com/hyperi-io/merrow/commit/97a24a15cd1db093a97ea785e114a3cf92ed40b8))

## [0.1.21](https://github.com/hyperi-io/merrow/compare/v0.1.20...v0.1.21) (2026-12-22)

### Bug Fixes

* **layout:** centre the boxes of one rank ([ec5cc52](https://github.com/hyperi-io/merrow/commit/ec5cc520f035cdddf8b28657bd0438e671a2a3ab)), closes [mermaid-js/mermaid#7911](https://github.com/mermaid-js/mermaid/issues/7911)

## [0.1.20](https://github.com/hyperi-io/merrow/compare/v0.1.19...v0.1.20) (2026-12-20)

### Bug Fixes

* **graph:** let a diagram file accept lint findings ([0a173c0](https://github.com/hyperi-io/merrow/commit/0a173c00ec77cbb1371b6266a1c0d4ed57908576))

## [0.1.19](https://github.com/hyperi-io/merrow/compare/v0.1.18...v0.1.19) (2026-12-19)

### Bug Fixes

* **ci:** pin the commit-msg hook's uvx fallback to Python 3.15 ([f1ffb46](https://github.com/hyperi-io/merrow/commit/f1ffb46f14230003aa6cf5ad61d93401ed624258))
* **style:** name merrow chart for dot, dumbbell and heat charts ([6624fc5](https://github.com/hyperi-io/merrow/commit/6624fc5e60ed9fcad1b578f702b650bf02175f4f)), closes [#D3D3D3](https://github.com/hyperi-io/merrow/issues/D3D3D3) [#2D333B](https://github.com/hyperi-io/merrow/issues/2D333B)
* **write:** parse optional undirected edges and disable stages ([e817c77](https://github.com/hyperi-io/merrow/commit/e817c7716f2110530a3b254951c259a94f281c80))

## [0.1.18](https://github.com/hyperi-io/merrow/compare/v0.1.17...v0.1.18) (2026-12-19)

### Bug Fixes

* **docs:** name the user settings file in the README's layers ([0d39ab6](https://github.com/hyperi-io/merrow/commit/0d39ab69e1f416b2df2826b232f328451e246ad4))
* **lint:** flag arrows ending on invisible groups ([801cdac](https://github.com/hyperi-io/merrow/commit/801cdac60b325b476f189ae3a448a78b8084a87f))

## [0.1.17](https://github.com/hyperi-io/merrow/compare/v0.1.16...v0.1.17) (2026-12-19)

### Bug Fixes

* **docs:** rewrite the README, hero and docs pages ([8e4fa64](https://github.com/hyperi-io/merrow/commit/8e4fa643908f134b9faa93a47b8c214648cb6176))
* **lint:** accept a finding per diagram and sign web clips in off camera ([8eef392](https://github.com/hyperi-io/merrow/commit/8eef39290cf54a012efd63eb96ee83466ae278ee))
* **render:** paint gradients, glow, logos and arrow dots for web pages ([e490d5f](https://github.com/hyperi-io/merrow/commit/e490d5f53819bdd9302d625e8c8724fe9401ad07))

## [0.1.16](https://github.com/hyperi-io/merrow/compare/v0.1.15...v0.1.16) (2026-12-19)

### Bug Fixes

* **clip:** resolve a relative --out and read on: as a key ([86cf771](https://github.com/hyperi-io/merrow/commit/86cf771fe5442708480c7210c74c463c42baef4c))
* **docs:** fit the architecture diagram to the page width ([c38b312](https://github.com/hyperi-io/merrow/commit/c38b31275f85568a462f610c02cfa5a3a8f421bb))
* **docs:** wrap the source register's bare URLs ([7b8bc98](https://github.com/hyperi-io/merrow/commit/7b8bc98d7481924f489d36398c7b43ca44a39ba4))
* **lint:** compare cylinder heights only with cylinders ([c977d4c](https://github.com/hyperi-io/merrow/commit/c977d4cb44a3e710bda0676986364cef45995072))
* **quality:** name code reached outside vulture's view ([996d929](https://github.com/hyperi-io/merrow/commit/996d9293f28a933cdb633f8c990a4ebdafad9ac0))
* **render:** move the embedded font out of the chart drawer ([2d24edf](https://github.com/hyperi-io/merrow/commit/2d24edf55296f3058463414dd9e3e179d64311df))
* **render:** scope every SVG id to its diagram ([2e9066b](https://github.com/hyperi-io/merrow/commit/2e9066b07944943ed2cddade5ccf4fa6f2e96732))
* **test:** filter pydot's pyparsing deprecation warning ([78d78f6](https://github.com/hyperi-io/merrow/commit/78d78f6a49bd484684e8cbfd293aa6d81f9afdf8))
* **write:** keep a group that is a step in the flow a column ([3744f55](https://github.com/hyperi-io/merrow/commit/3744f55f08feaedb5d500772a772fcda65d2b9cb))

## [0.1.15](https://github.com/hyperi-io/merrow/compare/v0.1.14...v0.1.15) (2026-12-19)

### Bug Fixes

* **lint:** report stale fenced diagrams ([8e0d546](https://github.com/hyperi-io/merrow/commit/8e0d5464af9fd01920dfd862f8d0256c53caf1cc))

## [0.1.14](https://github.com/hyperi-io/merrow/compare/v0.1.13...v0.1.14) (2026-12-19)

### Bug Fixes

* **chart:** draw house-look charts from data files ([#64](https://github.com/hyperi-io/merrow/issues/64)) ([3ef66f4](https://github.com/hyperi-io/merrow/commit/3ef66f486e30cc12ee44211fc1ecda2794e66284))
* **ci:** pass the CI tools app key to hyperi-ci's workflow ([#61](https://github.com/hyperi-io/merrow/issues/61)) ([b71c228](https://github.com/hyperi-io/merrow/commit/b71c22811129d7e5375ecabb70f284dcaf8e09e1))
* **ci:** select runners from the org map ([d61c1ee](https://github.com/hyperi-io/merrow/commit/d61c1eeb9bd2196f241a021b79184df5939724e7))
* **ci:** take the macOS and Windows install runners from the org map ([79b8236](https://github.com/hyperi-io/merrow/commit/79b82364d0787e7e96d782809600df5ac0c2cfac))
* **clip:** hold an end frame and save a frame for each scene ([#67](https://github.com/hyperi-io/merrow/issues/67)) ([404fae0](https://github.com/hyperi-io/merrow/commit/404fae06f473f5a6f52e3eada2f2fc21c6ad3700))
* **clip:** name a missing ttyd before a terminal recording ([96ac33b](https://github.com/hyperi-io/merrow/commit/96ac33bc3f4b874b89cb39f2497c000a7d2a960a))
* **clip:** record terminal and web clips as animated images ([#66](https://github.com/hyperi-io/merrow/issues/66)) ([d79c4c0](https://github.com/hyperi-io/merrow/commit/d79c4c0cf27f2b9bcf256627d575dc3cd8746210))
* **deps:** update dompurify to 3.5.1 ([1e32675](https://github.com/hyperi-io/merrow/commit/1e32675d4a7e0acc261409d5f38c2de9e5e1210e))
* **download:** use local DNS and allow private addresses ([#63](https://github.com/hyperi-io/merrow/issues/63)) ([72d8e81](https://github.com/hyperi-io/merrow/commit/72d8e81867d04c112be6e16f3801ffd6ace17d34))
* **layout:** balance flowcharts and lint their alignment ([9d8fe48](https://github.com/hyperi-io/merrow/commit/9d8fe48511183f7ce2b7121be2f991a83149419f))
* **packs:** build a missing icon pack the first time a diagram needs it ([#62](https://github.com/hyperi-io/merrow/issues/62)) ([6e69804](https://github.com/hyperi-io/merrow/commit/6e69804cecdbbe9449b7b2112e989d7b014a05d4))
* **render:** hide blank arrow labels and lint stray marks ([6ba20de](https://github.com/hyperi-io/merrow/commit/6ba20dea0c19f4b9af07d8fc2d37badf96b02619))
* **sources:** re-pin publisher sources ([2a04df4](https://github.com/hyperi-io/merrow/commit/2a04df4035fa46696b1683b52032df7df2dd80b7))
* update lint, render, downloads and readers ([a1b8d14](https://github.com/hyperi-io/merrow/commit/a1b8d1499a8005a781ee5a02fb1f78abf61b29f2))

## [0.1.13](https://github.com/hyperi-io/merrow/compare/v0.1.12...v0.1.13) (2026-11-28)

### Bug Fixes

* validate inputs, restrict rendering and correct config order ([807c93e](https://github.com/hyperi-io/merrow/commit/807c93eb03c125d8927bd59a60a3e93937524b26))

## [0.1.12](https://github.com/hyperi-io/merrow/compare/v0.1.11...v0.1.12) (2026-11-20)

### Bug Fixes

* **lint:** skip multiline HTML comments ([6f24022](https://github.com/hyperi-io/merrow/commit/6f240225cb27db274fd435c3329815ef48dbc759))
* **profile:** name the key a profile lacks ([e9c58d3](https://github.com/hyperi-io/merrow/commit/e9c58d3b6f795e3fa7637fe5cbf17cef574a35e9))
* **profile:** reject profiles that waive page findings ([e648975](https://github.com/hyperi-io/merrow/commit/e6489758506edc5b96b8549d5f734f85e0e0e9b7))

## [0.1.11](https://github.com/hyperi-io/merrow/compare/v0.1.10...v0.1.11) (2026-11-20)

### Bug Fixes

* **packaging:** make plain merrow the core install ([f0753fe](https://github.com/hyperi-io/merrow/commit/f0753fea0d57340b83c98cde2e24f9e94979ca5b))

## [0.1.10](https://github.com/hyperi-io/merrow/compare/v0.1.9...v0.1.10) (2026-11-19)

### Bug Fixes

* **apply:** reject unpaired markers before writing ([6a0c61f](https://github.com/hyperi-io/merrow/commit/6a0c61f5502d5354097a4c4e7f486fd8be476de0))

## [0.1.9](https://github.com/hyperi-io/merrow/compare/v0.1.8...v0.1.9) (2026-11-19)

### Bug Fixes

* **apply:** refresh a pasted house block in place ([054e703](https://github.com/hyperi-io/merrow/commit/054e703bc9fbcbc82fbf788ed6528349dd23fa75))

## [0.1.8](https://github.com/hyperi-io/merrow/compare/v0.1.7...v0.1.8) (2026-11-19)

### Bug Fixes

* **config:** move page limits to destinations ([bdde135](https://github.com/hyperi-io/merrow/commit/bdde1356f8348e90c068c71d8702d30547bd9346))
* **lint:** give every finding an id ([610eaac](https://github.com/hyperi-io/merrow/commit/610eaace08ba28c24e52830abc5fa39aacf992ed))
* **lint:** pick diagram format by destination ([b6c044f](https://github.com/hyperi-io/merrow/commit/b6c044fe0e1df601752fac98205db6a4968dd867))
* **render:** set a fixed seed for Mermaid ([d513ccd](https://github.com/hyperi-io/merrow/commit/d513ccd0693fc304bfa02d99076aaa2ab0e6c1fd))

## [0.1.7](https://github.com/hyperi-io/merrow/compare/v0.1.6...v0.1.7) (2026-11-19)

### Bug Fixes

* **aws:** limit diagram width and add a hint for unquoted commas ([af78874](https://github.com/hyperi-io/merrow/commit/af78874117fcd0305a9513a93939b0dfad932754))

## [0.1.6](https://github.com/hyperi-io/merrow/compare/v0.1.5...v0.1.6) (2026-11-19)

### Bug Fixes

* **lint:** check R2 and allow two-row pairs ([5d406d0](https://github.com/hyperi-io/merrow/commit/5d406d03c694a1bb71ac911bf58ae5bbcf8641cf))

## [0.1.5](https://github.com/hyperi-io/merrow/compare/v0.1.4...v0.1.5) (2026-11-19)

### Bug Fixes

* **merrow:** list pack objects, use file profiles, fix dark boxes ([3ad8bd6](https://github.com/hyperi-io/merrow/commit/3ad8bd6f2e4698290319a4393c2430923f7740c5))

## [0.1.4](https://github.com/hyperi-io/merrow/compare/v0.1.3...v0.1.4) (2026-11-19)

### Bug Fixes

* **pack:** build multiple packs and publish icon diagrams as SVGs ([ef44d57](https://github.com/hyperi-io/merrow/commit/ef44d572a370bcead268668a6381a897c408155d))

## [0.1.3](https://github.com/hyperi-io/merrow/compare/v0.1.2...v0.1.3) (2026-11-19)

### Bug Fixes

* **lint:** narrow the R6 icon exception ([4e414c9](https://github.com/hyperi-io/merrow/commit/4e414c9efd948d67e754f6c93c7074378914ee9d))

## [0.1.2](https://github.com/hyperi-io/merrow/compare/v0.1.1...v0.1.2) (2026-11-19)

### Bug Fixes

* **install:** fetch a pinned, hash-checked uv ([00ed30a](https://github.com/hyperi-io/merrow/commit/00ed30ab9471ac566a6be0a8d17ffd5efa102553))
* **skill:** ship the diagram rules with the skill ([6f3717e](https://github.com/hyperi-io/merrow/commit/6f3717e4a829ee34a52db83951361d84b4bba0ff))

## [0.1.1](https://github.com/hyperi-io/merrow/compare/v0.1.0...v0.1.1) (2026-11-18)

### Bug Fixes

* **merrow:** add an installer for Linux and macOS ([b3c3341](https://github.com/hyperi-io/merrow/commit/b3c33413fdf5329e67494bac4dbf672da092c911))
* **merrow:** add five openly licensed icon sources ([ebba778](https://github.com/hyperi-io/merrow/commit/ebba7781fc93bb36947aac127ad3ff5664757672))
* **merrow:** allow objects blocks in diagram files ([56afdf2](https://github.com/hyperi-io/merrow/commit/56afdf2c13aa680ad97443165b02e420b7692833))
* **merrow:** build icon packs from PDF ([f7e8b99](https://github.com/hyperi-io/merrow/commit/f7e8b995809d2a789d13b2653cc86d7633c3e026))
* **merrow:** clean pack icons and kill timed-out browser installs ([1a8e913](https://github.com/hyperi-io/merrow/commit/1a8e9132e13ea75499c3f5ca25ac54de61a5fe6a))
* **merrow:** draw a group of unlinked members as a row ([de7aaa7](https://github.com/hyperi-io/merrow/commit/de7aaa781011ccc8e8b9177dfdb474a4bf16c971))
* **merrow:** draw one AZ as xN in the agent skill ([59bf457](https://github.com/hyperi-io/merrow/commit/59bf457e58ceadb3d5f17745a0f4f9c894dac1d3))
* **merrow:** fix dark theme icons and diagrams ([b5c3a10](https://github.com/hyperi-io/merrow/commit/b5c3a10347bbd8d26bb82632760ed176f077b2de))
* **merrow:** fix diagram booleans, house outlines and SVG path size ([a23edee](https://github.com/hyperi-io/merrow/commit/a23edee9d5c5f9d090ff90b7799453e2ef8d9afd))
* **merrow:** generate Kubernetes objects ([20ba8fd](https://github.com/hyperi-io/merrow/commit/20ba8fd28449b1410032dd57d303af045f59769e))
* **merrow:** ignore hyperi-ci's JUnit report ([8c9ddeb](https://github.com/hyperi-io/merrow/commit/8c9ddebcf82a397d27edece7296f1d7735f07382))
* **merrow:** make an object for every titled icon in a built pack ([3fcd9a3](https://github.com/hyperi-io/merrow/commit/3fcd9a3a612aca629aeeead195daa05b3f280c0d))
* **merrow:** publish releases to PyPI ([8f592de](https://github.com/hyperi-io/merrow/commit/8f592de8d00c2f9e81165f62cdfe798798e072e8))
* **merrow:** read PDF diagram pages into the graph ([639e069](https://github.com/hyperi-io/merrow/commit/639e069a42b564dc4439bbf92672b643e12e6efd))
* **merrow:** ship a starter icon pack ([7fb58ed](https://github.com/hyperi-io/merrow/commit/7fb58eda9cdb089528889c6c6b960c399df9f48d))
* **merrow:** stack boundary diagrams past the column limit ([4fba24a](https://github.com/hyperi-io/merrow/commit/4fba24a0167067afc910bfa4bdd60605242f252d))
* **merrow:** style sequence, ER and class fences ([8404c18](https://github.com/hyperi-io/merrow/commit/8404c18ef258c812d91dc2ec3d53f1105d809b84))
* **merrow:** write Mermaid without a browser ([11f40a7](https://github.com/hyperi-io/merrow/commit/11f40a7462b83c776541f5b89597a65fa582422b))

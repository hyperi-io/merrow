# Icon pack licence verdicts

This page gives the licence verdict for each pack a profile draws with, and for the Microsoft sets merrow builds no source for. Every publisher source found is in the [source register](source-register.yaml), one record a package. `src/merrow/sources.yaml` is what merrow builds, pinned in `src/merrow/sources.lock.yaml`.

Whether a converted pack may sit in a repo, by publisher:

| Publisher | Terms | Commit the pack |
| --- | --- | --- |
| AWS | Diagram use only, no redistribution | no |
| Azure | Diagram use, no stencil. No source built | ? |
| Google Cloud | None published | no |
| Oracle OCI | None published | no |
| IBM Cloud | No licence in the repo | no |
| Kubernetes | Apache-2.0 | yes, with attribution |
| Microsoft 365 Visio | As Azure. No source built | ? |
| IBM Carbon | Apache-2.0 | yes, with its LICENSE |
| HashiCorp | MPL-2.0 | yes, with its LICENSE |
| Tabler | MIT | yes, with its LICENSE |
| Red Hat | CC BY 4.0 | yes, with attribution |
| Interop Tokyo ShowNet NOC | CC BY 4.0 | yes, with attribution |
| Apache Software Foundation | Apache-2.0 logos, ASF trademarks | yes, with attribution |

A `?` is a legal call nobody has made yet. A diagram rendered with publisher icons is the permitted use ("to create architecture diagrams"), so a rendered SVG diagram can be committed. Redistributing the pack itself is what the terms don't grant.

## Each publisher's terms

The closed sets, with their terms quoted where there are any:

- AWS, the icon package and PPTX toolkit: use them "to create architecture diagrams". Don't crop, flip, rotate or change an icon, and keep its predefined size and colour. Don't group them with non-approved icons. Custom service groups are allowed (deck slide 26). There's no redistribution grant, and no CC BY-ND on AWS's page.
- Azure, the icon zip: use in diagrams, training or docs, and "copy, distribute, and display the icons only for the permitted use". Don't crop, rotate or distort. There's no Visio stencil.
- Google Cloud, the core, category and legacy sets: no terms on the page or in the zips. Iconify's `gcp` pack is the deprecated legacy 2-tone set, labelled Apache-2.0 by Iconify alone.
- Microsoft 365 Visio templates: the same Microsoft terms as Azure.
- Oracle OCI, the Visio stencils: no terms on Oracle's diagram graphics page or in the zip's Readme.
- IBM Cloud, `IBM-Cloud/architecture-icons`: the repo has no LICENSE and its README has no licence text.

The rest use an open licence:

- Kubernetes, kubernetes/community `icons/`: Apache-2.0.
- IBM Carbon, `@carbon/icons`, the 32 px set without `ibm-*` and `logo-*`: Apache-2.0, LICENSE in the package.
- HashiCorp, `@hashicorp/flight-icons`, the 24 px set: MPL-2.0, LICENSE.md in the package. Product logos stay HashiCorp's trademarks.
- Tabler, `@tabler/icons`, the outline set without `brand-*`: MIT, LICENSE in the package.
- Red Hat, red-hat-icons `src/standard`: "Red Hat icons are licensed under a Creative Commons Attribution 4.0 International license" and "If you redistribute these icons, Red Hat should be given attribution."
- Interop Tokyo ShowNet NOC, shownet-icons `svg`: "ShowNet Icons is licensed under a Creative Commons Attribution 4.0 International License." (LICENSE.txt)
- Apache Software Foundation, the Kafka, Flink, Iceberg and Spark logos, one PDF each: "our graphic logos are licensed to the public under the Apache License" (apache.org/foundation/marks). The names and logos stay ASF trademarks.

## What merrow does about it

- It fetches every publisher pack at build time, the first time a diagram needs one or by `merrow pack build`, and caches it outside the repo by default.
- It ships one pack, `starter`: a small set of Carbon icons with Carbon's LICENSE beside it.
- It paints a monochrome open set that sets no colour (Carbon, Red Hat) in the theme's icon colour, through the source's `fill`.
- It never recolours an icon that sets its own colour, and keeps each icon's artwork size. The Apache logos are the exception: each PDF is fitted to a 96 px square.
- AWS ships each service icon drawn separately at 16, 32, 48 and 64 px. The pack keeps the 64 px artwork, and the 32 px one for a custom service group.
- It draws AWS groups in AWS's styles alone, plus AWS's custom-group recipe for a service group.
- It draws the public subnet solid, as AWS's Groups slide does. AWS's Chef example dashes it.

Google's core set is small, with most products mapped to a category icon. Its 2-tone set is deprecated.

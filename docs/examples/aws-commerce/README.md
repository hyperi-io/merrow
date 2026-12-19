# aws-commerce

An online shop drawn from the generated AWS objects.

![L2 Services -- Adobe Commerce on AWS, application tier. The internal load balancer spreads requests over Magento in two Availability Zones. Magento uses OpenSearch, ElastiCache for Redis, Aurora and EFS, and Aurora keeps its standby in the second zone.](commerce-app-light.svg#gh-light-mode-only)
![L2 Services -- Adobe Commerce on AWS, application tier. The internal load balancer spreads requests over Magento in two Availability Zones. Magento uses OpenSearch, ElastiCache for Redis, Aurora and EFS, and Aurora keeps its standby in the second zone.](commerce-app-dark.svg#gh-dark-mode-only)

*Figure 1. L2 Services -- Adobe Commerce on AWS, application tier.* Source: [commerce-app.yaml](commerce-app.yaml), Mermaid: [commerce-app.mmd](commerce-app.mmd).

![L2 Services -- Adobe Commerce on AWS, edge. Route 53 resolves shoppers to CloudFront behind AWS WAF. A public load balancer spreads requests over Varnish in two Availability Zones, which passes misses to the application tier.](commerce-edge-light.svg#gh-light-mode-only)
![L2 Services -- Adobe Commerce on AWS, edge. Route 53 resolves shoppers to CloudFront behind AWS WAF. A public load balancer spreads requests over Varnish in two Availability Zones, which passes misses to the application tier.](commerce-edge-dark.svg#gh-dark-mode-only)

*Figure 2. L2 Services -- Adobe Commerce on AWS, edge.* Source: [commerce-edge.yaml](commerce-edge.yaml), Mermaid: [commerce-edge.mmd](commerce-edge.mmd).

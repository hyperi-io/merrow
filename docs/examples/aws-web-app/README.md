# aws-web-app

A web app's edge and tiers on AWS, plus a slide-size version.

![L2 Services -- Web application on AWS, edge. Route 53 sends web clients through AWS WAF to CloudFront, which serves static content from S3 and passes the rest to the public load balancer. AWS Certificate Manager holds the load balancer's certificate.](web-app-edge-light.svg#gh-light-mode-only)
![L2 Services -- Web application on AWS, edge. Route 53 sends web clients through AWS WAF to CloudFront, which serves static content from S3 and passes the rest to the public load balancer. AWS Certificate Manager holds the load balancer's certificate.](web-app-edge-dark.svg#gh-dark-mode-only)

*Figure 1. L2 Services -- Web application on AWS, edge.* Source: [web-app-edge.yaml](web-app-edge.yaml), Mermaid: [web-app-edge.mmd](web-app-edge.mmd).

![L2 Services -- Web application on AWS, for a slide. Route 53 sends web clients through AWS WAF to CloudFront and the public load balancer. Web servers call application servers through an internal load balancer, and the application servers use RDS, ElastiCache and EFS. Every tier runs in two Availability Zones.](web-app-slide-light.svg)

*Figure 2. L2 Services -- Web application on AWS, for a slide.* Source: [web-app-slide.yaml](web-app-slide.yaml), Mermaid: [web-app-slide.mmd](web-app-slide.mmd).

![L2 Services -- Web application on AWS, tiers. The web servers call the application servers through an internal load balancer. The application servers use RDS, ElastiCache and EFS, and every tier runs in two Availability Zones.](web-app-tiers-light.svg#gh-light-mode-only)
![L2 Services -- Web application on AWS, tiers. The web servers call the application servers through an internal load balancer. The application servers use RDS, ElastiCache and EFS, and every tier runs in two Availability Zones.](web-app-tiers-dark.svg#gh-dark-mode-only)

*Figure 3. L2 Services -- Web application on AWS, tiers.* Source: [web-app-tiers.yaml](web-app-tiers.yaml), Mermaid: [web-app-tiers.mmd](web-app-tiers.mmd).

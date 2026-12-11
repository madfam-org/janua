# Janua Documentation

Complete documentation for the Janua self-hosted authentication platform.

## 📚 Documentation Structure

### Getting Started
- **[Quick Start Guide](guides/QUICK_START.md)** - Get Janua running in 5 minutes
- **[Installation](developers/getting-started/README.md)** - Complete installation instructions
- **[Development Guide](development/DEVELOPMENT.md)** - Local development setup

### Core Documentation
- **[API Reference](api/API_REFERENCE.md)** - Complete API documentation
- **[Architecture](architecture/ARCHITECTURE.md)** - System architecture and design
- **[Deployment](deployment/DEPLOYMENT.md)** - Production deployment guide
- **[Security](security/SECURITY.md)** - Security features and best practices

### User Guides
- **[React SDK](guides/react-sdk-complete-guide.md)** - React integration guide
- **[Vue SDK](guides/vue-sdk-complete-guide.md)** - Vue.js integration guide
- **[Flutter SDK](guides/flutter-sdk-complete-guide.md)** - Flutter mobile integration
- **[SSO Integration](guides/SSO_INTEGRATION_GUIDE.md)** - Single Sign-On setup
- **[Machine-to-Machine Auth](guides/machine-to-machine-authentication-guide.md)** - Service-account OAuth clients for automated ecosystem runs
- **[Issuer, JWKS and audience](reference/ISSUER_AND_JWKS.md)** - How to verify any Janua token: issuer selection, JWKS key selection (with and without `kid`), the `type` check, `aud` per token type
- **[Service Tokens](service-tokens.md)** - Decision record and integration contract for `client_credentials` service clients (token issuance, token shape, JWKS verification)
- **[jwt-bearer grant](jwt-bearer-grant.md)** - RFC 7523: one machine key, one technical account, a short person-shaped token with no `auth_time`; platform-admin registration, public keys only, threat model
- **[Claims de organización y service principals](architecture/CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md)** - Organization, role and tier claims on session and OIDC tokens (Spanish)
- **[MFA Guide](guides/mfa-2fa-implementation-guide.md)** - Multi-factor authentication
- **[Compliance Features](guides/COMPLIANCE_FEATURES_GUIDE.md)** - GDPR, SOC2, compliance

### Enterprise Features

Claim statuses below come from the [GA Claim Matrix](enterprise/GA_CLAIM_MATRIX.md) —
the source of truth for what may be sold as available.

- **[GA Claim Matrix](enterprise/GA_CLAIM_MATRIX.md)** - Current supported/beta/roadmap claim control
- **[Enterprise Overview](enterprise/ENTERPRISE_FEATURES.md)** - Enterprise capabilities
- **[SSO Guide](enterprise/sso-integration-guide.md)** - Enterprise SAML SSO setup *(roadmap/beta — implementation exists, not commercially GA)*
- **[RBAC Setup](enterprise/enterprise-rbac-setup-guide.md)** - Role-based access control *(beta)*
- **[SCIM Provisioning](guides/SCIM_PROVISIONING_GUIDE.md)** - User provisioning *(roadmap — not sellable yet)*
- **[Audit & Compliance](enterprise/audit-compliance-guide.md)** - Enterprise compliance *(audit logs beta; compliance exports roadmap)*

### Migration & Integration
- **[Cloud to Self-Hosted](migration/cloud-to-self-hosted.md)** - Migration guide
- **[Auth0 Migration Tool](../scripts/migration/README.md)** - Auth0 to Janua migration
- **[Integrations](enterprise/integrations/README.md)** - Third-party integrations

### Reference
- **[API Specification](reference/API_SPECIFICATION.md)** - OpenAPI specification
- **[Troubleshooting](troubleshooting/common-issues.md)** - Common issues and solutions
- **[Changelog](CHANGELOG.md)** - Version history
- **[Roadmap](ROADMAP.md)** - Future plans

### Internal Documentation
- **[Reports](internal/reports/)** - Analysis and assessment reports
- **[Operations](internal/operations/)** - Operational procedures
- **[Testing](internal/testing/)** - Test documentation
- **[Claude Sessions](internal/claude-sessions/)** - Development session notes

### Archives
- **[Historical](historical/)** - Archived/deprecated documentation
- **[2025-11 Archive](archive/2025-11/)** - November 2025 archived docs
- **[Rebranding Docs](.archive/rebranding-2025-11/)** - Plinto → Janua rebranding documentation

## 🔍 Quick Links

### For Developers
- [API Documentation](api/API_DOCUMENTATION.md)
- [SDKs Overview](../packages/)
- [GraphQL API](GRAPHQL_API_REFERENCE.md)
- [Testing Guide](E2E_TESTING_GUIDE.md)

### For DevOps
- [Deployment Guide](deployment/DEPLOYMENT.md)
- [Production GitOps reconcile](runbooks/production-gitops-reconcile.md) — promote, Argo sync, Kyverno, GHCR
- [Runbooks index](runbooks/README.md)
- [Data-subject request access and audit](runbooks/data-subject-request-access-audit.md)
- [Incident: 2026-06-15 website rollout](runbooks/incidents/2026-06-15-janua-website-prod-rollout.md)
- [PP.3b staging → prod pipeline](PP_3B_STAGING_PIPELINE.md)
- [Monitoring Setup](deployment/MONITORING_SETUP.md)
- [Production Readiness](deployment/PRODUCTION_READINESS_REPORT.md)
- [Commercial GA Remediation](internal/operations/COMMERCIAL_GA_REMEDIATION_PLAN.md)
- [Railway Deployment](internal/operations/RAILWAY_DEPLOYMENT.md)

### For Product Teams
- [User Journeys](user-journeys/)
- [Beta Launch Checklist](BETA_LAUNCH_CHECKLIST.md)
- [Beta Onboarding](BETA_ONBOARDING_GUIDE.md)
- [Marketing Design](guides/MARKETING_DESIGN.md)

### For Business
- [Business Development](business/BIZ_DEV.md)
- [Comparison to Alternatives](../README.md#comparison-to-alternatives)
- [Pricing Strategy](../README.md#is-this-production-ready)
- [Commercial GA Remediation](internal/operations/COMMERCIAL_GA_REMEDIATION_PLAN.md)

## LLM-Friendly Documentation

Janua follows the [llmstxt.org](https://llmstxt.org) specification for AI-readable documentation:
- **[llms.txt](../llms.txt)** - Concise documentation index
- **[llms-full.txt](../llms-full.txt)** - Complete technical reference
- **[Online](https://janua.dev/llms.txt)** - Web-accessible version

## 📖 Documentation Standards

This documentation follows these principles:

1. **Accuracy First** - All examples are tested and functional
2. **Up-to-Date** - Documentation is versioned and maintained
3. **User-Focused** - Written for the intended audience (developers, DevOps, business)
4. **Complete** - All features documented with examples
5. **Searchable** - Clear structure with cross-references

## 🤝 Contributing

Found an issue or want to improve documentation?

1. Read [CONTRIBUTING.md](../CONTRIBUTING.md)
2. Check [Documentation Guidelines](CONTENT_GUIDELINES.md)
3. Submit a pull request

## 📬 Support

- **GitHub Issues**: [Report bugs or request features](https://github.com/madfam-org/janua/issues)
- **Documentation Issues**: Tag with `documentation` label
- **Security Issues**: security@madfam.io (private disclosure)

---

**Last Updated**: May 25, 2026  
**Documentation Version**: 1.0.0 (Post-Rebranding)

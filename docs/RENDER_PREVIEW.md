# Render preview deployment

`render.yaml` defines a free Render web service and PostgreSQL database. The
backend Docker image builds the React frontend and serves it from the same
origin, so `/api` requests and secure login cookies use the service URL.

## Deploy

1. Push this repository and the intended application changes to a Git provider
   connected to Render.
2. In Render, choose **New → Blueprint**, connect the repository, and select
   `render.yaml`.
3. Review the Blueprint resources and apply it. The preview URL will be shown
   on the `bhashabridge-preview` web service after its first successful deploy.
4. Open that URL and check `/api/health/ready` if the page does not load.

The container runs the existing database migration command before starting
Uvicorn. Render supplies the public URL and port; the start script derives the
application origin and matching CORS origin from that URL.

## Preview limits

- The free web service sleeps after 15 minutes without traffic and usually
  needs about a minute to wake.
- Free Render Postgres expires 30 days after creation. Upgrade it before expiry
  to retain preview data, or treat the preview database as disposable.
- This profile uses the lightweight modular translation engine and local
  explanations. Neural translation models and Gemini are not configured.
- This preview enables self-service account registration. Existing production
  deployments continue to require invitations unless they explicitly change
  that setting.

See [Render's free instance limits](https://render.com/docs/free) before using
this preview for real learner data.

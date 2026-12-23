# FrictionLabs example repo

A tiny static site (`site/`) with a deliberately confusing contact form, plus a workflow that
runs FrictionLabs on every pull request.

1. Add a repository secret `GROQ_API_KEY` (free key from console.groq.com).
2. Open a pull request. The workflow serves `site/` on the runner, points FrictionLabs at it,
   and posts the friction report on the PR. It fails the check if a major (3) or blocker (4)
   friction point is found.
3. Fix the form (add a label to the icon button, make the error message specific) and push:
   the comment updates and the check goes green.

For a real project, replace the "serve site/" step with your preview deployment URL
(Vercel, Netlify and Render all expose one per PR) and pass it as `url`.

# FactProof frontend

React single-page UI for FactProof. It is built with Create React App through CRACO and uses Yarn 1 (`packageManager` pins `yarn@1.22.22`).

```bash
cp .env.example .env            # REACT_APP_BACKEND_URL defaults to http://localhost:8001
yarn install --frozen-lockfile
yarn start                      # development server
yarn test --watchAll=false      # Jest tests
yarn build                      # production bundle in build/
```

See the [root README](../README.md) for the architecture, backend setup, configuration, and API reference.

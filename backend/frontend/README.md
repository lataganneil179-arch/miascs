# React + TypeScript + Vite

This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

## API configuration

The MIASCS frontend uses `http://127.0.0.1:8000` during Vite development by default. In production, it uses the same origin as the frontend unless `VITE_API_URL` is set at build time to the API's origin (for example, `https://api.example.com`). When the frontend and API use different origins, add the frontend origin to the backend's `CORS_ORIGINS`.

Run the frontend through a web server; opening `index.html` as a `file://` URL cannot call the API.

## Staff admin portal

The staff dashboard is a separate page at `/admin.html`; it does not add an admin option to the patient login. Start the frontend with `npm run dev`, then open `http://localhost:5173/admin.html`.

There is no default admin password. If no administrator account already exists, first configure a valid Firebase service account, then run `python create_admin.py` from the `backend` folder. This prompts for the new admin details and stores a password hash in Firestore. Keep Firebase credentials and `.env` files out of source control.

The dashboard supports admin sign-in, appointment review, patient access activation, live queue advancement, certificate-request review, announcement publishing, and appointment CSV export. Signed-in patients can submit certificate requests from the patient portal; staff can approve or reject them in the admin dashboard.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the ESLint configuration

If you are developing a production application, we recommend updating the configuration to enable type-aware lint rules:

```js
export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...

      // Remove tseslint.configs.recommended and replace with this
      tseslint.configs.recommendedTypeChecked,
      // Alternatively, use this for stricter rules
      tseslint.configs.strictTypeChecked,
      // Optionally, add this for stylistic rules
      tseslint.configs.stylisticTypeChecked,

      // Other configs...
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])

```

You can also install [eslint-plugin-react-x](https://npmx.dev/package/eslint-plugin-react-x) and [eslint-plugin-react-dom](https://npmx.dev/package/eslint-plugin-react-dom) for React-specific lint rules:

```js
// eslint.config.js
import reactX from 'eslint-plugin-react-x'
import reactDom from 'eslint-plugin-react-dom'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...
      // Enable lint rules for React
      reactX.configs['recommended-typescript'],
      // Enable lint rules for React DOM
      reactDom.configs.recommended,
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])

```

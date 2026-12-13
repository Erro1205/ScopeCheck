import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import { ToastProvider } from "./components/ui.jsx";
import { ActionProvider } from "./lib/hooks.jsx";
import "./index.css";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <ToastProvider>
        <ActionProvider>
          <App />
        </ActionProvider>
      </ToastProvider>
    </BrowserRouter>
  </StrictMode>,
);

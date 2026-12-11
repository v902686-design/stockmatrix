import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { AuthProvider } from "./auth";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { installErrorReporter } from "./errorReporter";
import "@fontsource-variable/inter/opsz.css";        // Inter with optical sizing: one typeface for text, headings and numbers
import "./styles.css";

installErrorReporter();

createRoot(document.getElementById("root")!).render(
  <StrictMode><ErrorBoundary><BrowserRouter><AuthProvider><App /></AuthProvider></BrowserRouter></ErrorBoundary></StrictMode>,
);

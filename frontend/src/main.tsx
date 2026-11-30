import React from "react";
import ReactDOM from "react-dom/client";

import App from "./App";
import { startErrorReporting } from "./errors";
import "./sheet.css";
import "./styles.css";
import "./theme.css";

import "@fontsource/alegreya/400-italic.css";
// Alegreya (OFL) з власного сервера: кирилиця з ґ/ї/є без звернень до Google — заголовки й текст книги.
// Лише накреслення, які справді вживає theme.css; підмножини вантажаться за unicode-range.
import "@fontsource/alegreya/400.css";
import "@fontsource/alegreya/700.css";
// JetBrains Mono (OFL) — коди й адреси, як у всій сім'ї voronin.app (--mono у theme.css).
import "@fontsource/jetbrains-mono/400.css";
// Onest (OFL) — шрифт інтерфейсу всієї сім'ї voronin.app: кнопки, поля, меню, підписи, таблиці (--ui).
import "@fontsource/onest/400.css";
import "@fontsource/onest/500.css";
import "@fontsource/onest/600.css";
import "@fontsource/onest/700.css";

const container = document.getElementById("root");
if (!container) throw new Error("Немає #root у index.html");

ReactDOM.createRoot(container).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);

// Помилки — у Sentry (EU), лише на dnd.voronin.app; SDK приходить окремим шматком, коли застосунок уже живий.
void startErrorReporting();

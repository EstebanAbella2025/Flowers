// ---------------------------------------------------------------------------
// textos.js — EDITA AQUÍ todo lo que se lee en la página.
// Los acentos y las tildes funcionan sin problema.
// ---------------------------------------------------------------------------
window.TEXTOS = {

  // ---- apariencia y ritmo -------------------------------------------------
  entrada: "Toca para entrar",            // texto de la pantalla inicial
  etiquetaPrompt: "Escribe algo aquí>",   // lo que se ve antes del campo de escritura
  eco: "Tú> ",                            // prefijo de lo que ella escribe (deja el espacio final)
  pausaEntreLineas: 3000,                 // ms de espera entre líneas (1000 = 1 segundo)
  cargando: true,                         // true = puntitos animados durante la espera
  pistaSalir: "> Para cerrar sesión escribe: salir",   // línea fija debajo del prompt
  // -------------------------------------------------------------------------

  // Líneas que se escriben solas al entrar (cada una en su renglón).
  arranque: [
    "> Iniciando sesión...",
    "> Buscando...",
    "> ...",
    "> Encontrado: [Mi mente cuando pienso en tí]",
    "> Cargando...",
    "> Generando imagen...",
    "> Un regalo que no se puede marchitar",
    "..."
  ],

  // Respuestas a lo que ella escriba. La clave se busca como texto contenido
  // (sin distinguir mayúsculas ni acentos). Añade las tuyas libremente.
  respuestas: {
    "te amo": "No tanto como yo.",
    "te quiero": "Yo a ti más. Mucho más.",
    "gracias": "Gracias a ti, por existir.",
    "flor": "Esta no se marchita: está hecha de texto.",
    "quien eres": "Un programa pequeño que te quiere mucho.",
    "hola": "Hola linda, esto es para tí.",
    "quién eres": "Un programa pequeño que te quiere mucho."
  },

  // Frases al azar cuando no coincide ninguna clave.
  porDefecto: [
    "Sigo aquí, en bucle, como esta flor.",
    "No tengo pétalos que caer.",
    "Prueba con: Te quiero",
    "Cada vez que vuelvas, vuelvo a florecer."
  ],

  // Lo que sale si escribe "ayuda".
  ayuda: [
    "comandos: te amo | gracias | flor | quien eres | salir",
    "o escribe lo que quieras: te respondo igual."
  ],

  // Dedicatoria final (se muestra al escribir "salir").
  final: "Para ti, un ramo de flores que nunca va a marchitar",

  // Línea que queda siempre al pie de la pantalla final.
  permanente: "Esta flor está hecha de texto: no tiene pétalos que caer.\ndura mientras exista una conexión en la web...",

  // Volumen de la música (0 a 1).
  volumen: 0.55,

  // Milisegundos de espera entre el arranque y el prompt.
  esperaPrompt: 12800
};

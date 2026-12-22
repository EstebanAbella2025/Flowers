// ---------------------------------------------------------------------------
// textos.js — EDITA AQUÍ todo lo que se lee en la página.
// Los acentos y las tildes funcionan sin problema.
// ---------------------------------------------------------------------------
window.TEXTOS = {

  // Líneas que se escriben solas al entrar (cada una en su renglón).
  arranque: [
    "> buscando algo que no se marchite...",
    "> descartando: flores reales ....... [se marchitan]",
    "> descartando: fotos ............... [se borran]",
    "> alternativa encontrada: caracteres",
    "> cargando flores.exe .............. [ok]"
  ],

  // Respuestas a lo que ella escriba. La clave se busca como texto contenido
  // (sin distinguir mayúsculas ni acentos). Añade las tuyas libremente.
  respuestas: {
    "te amo": "yo más. mucho más.",
    "te quiero": "yo más. mucho más.",
    "gracias": "gracias a ti, por existir.",
    "flor": "esta no se marchita: está hecha de texto.",
    "quien eres": "un programa pequeño que te quiere mucho.",
    "quién eres": "un programa pequeño que te quiere mucho."
  },

  // Frases al azar cuando no coincide ninguna clave.
  porDefecto: [
    "sigo aquí, en bucle, como esta flor.",
    "no tengo pétalos que caer.",
    "prueba con: te amo",
    "cada vez que vuelvas, vuelvo a florecer."
  ],

  // Lo que sale si escribe "ayuda".
  ayuda: [
    "comandos: te amo | gracias | flor | quien eres | salir",
    "o escribe lo que quieras: te respondo igual."
  ],

  // Dedicatoria final (se muestra al escribir "salir").
  final: "Para ti, que haces que hasta los caracteres florezcan.",

  // Línea que queda siempre al pie de la pantalla final.
  permanente: "esta flor está hecha de texto: no tiene pétalos que caer.\ndura mientras exista este link.",

  // Volumen de la música (0 a 1).
  volumen: 0.55,

  // Milisegundos de espera entre el arranque y el prompt.
  esperaPrompt: 1400
};

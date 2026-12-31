module.exports = {
  content: {
    relative: true,
    files: [
      './app/templates/**/*.html',
      './app/static/js/**/*.js',
      './app/analytics/pitch_deck_generator.py',
    ],
  },
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#eef2ff',
          500: '#6366f1',
          600: '#4f46e5',
          700: '#4338ca',
        },
        dark: {
          800: '#1e293b',
          900: '#0f172a',
          950: '#020617',
        },
      },
    },
  },
};

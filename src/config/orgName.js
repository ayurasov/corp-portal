// Название организации — настраиваемый параметр (продукт не привязан к конкретной компании).
// Задаётся на этапе сборки: VITE_ORG_NAME="Моя Компания" npm run build.
export const ORG_NAME = import.meta.env.VITE_ORG_NAME || 'Компания'

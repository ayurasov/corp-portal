# Фронтенд: сборка vite + nginx (статика + прокси /api на backend)
FROM node:22-alpine AS build
WORKDIR /build
COPY package.json package-lock.json* ./
RUN npm install
COPY . .
# Название организации — параметр продукта (не привязан к конкретной компании)
ARG VITE_ORG_NAME=""
ENV VITE_ORG_NAME=$VITE_ORG_NAME
RUN npm run build

FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /build/dist /usr/share/nginx/html
EXPOSE 80

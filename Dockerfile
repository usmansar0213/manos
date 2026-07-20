FROM node:20-alpine AS build

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY index.html ./
COPY vite.config.js ./
COPY public ./public
COPY src ./src

# Frontend Vite build-time API target (Cloud Run backend URL).
ENV VITE_API_BASE_URL=https://manos-backend-378887930759.asia-southeast2.run.app
ENV VITE_API_TOKEN=

RUN npm run build

FROM nginx:1.27-alpine

COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]

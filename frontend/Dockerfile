FROM node:26-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci --ignore-scripts
COPY . .
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
# Run as the image's built-in unprivileged "nginx" user: it needs its own cache dir and a
# writable pid file, and it can't bind ports below 1024, so nginx.conf listens on 8080.
RUN chown -R nginx:nginx /var/cache/nginx \
    && sed -i 's#^pid .*#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf
USER nginx
EXPOSE 8080

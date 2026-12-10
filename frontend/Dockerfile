
FROM node:20-alpine AS build

WORKDIR /app

# Copy package manifests first for better layer caching
COPY package.json package-lock.json ./

# Install dependencies and fail clearly if lockfile is inconsistent
RUN npm ci --verbose
# Copy frontend source
COPY . .

# API URL: use same-origin Caddy reverse proxy in production
ARG NEXT_PUBLIC_API_URL=/api/v1
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}

# Build Next.js application
ENV NODE_ENV=production
RUN npm run build

# Production runtime
FROM node:20-alpine AS runtime

WORKDIR /app

ENV NODE_ENV=production

COPY --from=build /app ./

EXPOSE 3000

CMD ["npm", "run", "start"]

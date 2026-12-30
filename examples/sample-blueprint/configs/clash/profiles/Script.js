function main(config) {
  config.rules = ['DOMAIN-SUFFIX,github.com,PROXY', ...(config.rules || [])];
  return config;
}

export default {
  base: './',
  build: {
    modulePreload: false,
    assetsInlineLimit: 1000000,
    cssCodeSplit: false,
    rollupOptions: {output: {inlineDynamicImports: true}}
  }
};

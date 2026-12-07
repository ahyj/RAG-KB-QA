<template>
  <router-view />
</template>

<script setup>
// App 根组件，只负责路由视图切换
</script>

<style>
/* 全局主题：简洁商务风，覆盖 Element Plus 主色为深蓝 */
:root {
  --el-color-primary: #1e4fa8;
  --el-color-primary-light-3: #6283c2;
  --el-color-primary-light-5: #8ea7d3;
  --el-color-primary-light-7: #bbcae5;
  --el-color-primary-light-8: #d2dcee;
  --el-color-primary-light-9: #eaf1fb;
  --el-color-primary-dark-2: #183f86;
  --el-border-radius-base: 6px;
}
body {
  margin: 0;
  font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
  background: #f5f6f8;
  color: #1f2937;
}
</style>

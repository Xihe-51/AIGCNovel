<script setup lang="ts">
import { RouterView } from 'vue-router'

</script>

<template>
  <RouterView :key="$route.name === 'View' ? $route.fullPath : undefined" />
</template>

<style>
body {
	background: white;
}
</style>

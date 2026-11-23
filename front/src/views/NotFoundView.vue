<template>
  <div class="not-found">
    <div class="not-found-box">
      <div class="code">404</div>
      <h1 class="title">页面走丢了</h1>
      <p class="desc">你要找的页面不存在，可能已被移动或删除。</p>
      <div class="actions">
        <el-button type="primary" size="large" round class="home-btn" @click="goHome">
          回到广场
        </el-button>
        <el-button size="large" round @click="goBack">返回上一页</el-button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()

const goHome = () => router.push('/home')

const goBack = () => {
  if (window.history.length > 1) {
    router.back()
  } else {
    router.push('/home')
  }
}
</script>

<style scoped lang="scss" src="./work/notFound.scss"></style>

<script setup lang="ts">
import { inject, ref } from 'vue'
import { client } from './m1/workspace'
import { login as authenticate, notice, pendingLogin } from './session'

const account = ref(inject('course-account', '')), password = ref(''), email = ref('')
const busy = ref(false), error = ref(''), register = ref(false)
const emit = defineEmits<{retry:[]}>()
async function login() {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    if (register.value) {
      await client('',()=>{})('/api/v1/d/accounts/students',
        {studentNumber:account.value.trim(),password:password.value,email:email.value},crypto.randomUUID())
      register.value = false
      notice.value = '账号已创建，请登录。'
    } else await authenticate(account.value.trim(), password.value)
  } catch(e) {
    if (pendingLogin()) emit('retry')
    else error.value = e instanceof TypeError ? '连接失败，请稍后重试。' : (e as Error).message
  } finally {
    password.value = ''
    busy.value = false
  }
}
</script>
<template>
    <div class="login panel">
      <div class="intro">
        <p>校园服务　/　统一登录</p>
        <h1>校园资源服务平台</h1>
        <span>预约座位、申请教室、提交报修。</span>
        <svg viewBox="0 0 480 240" aria-hidden="true">
          <circle cx="350" cy="84" r="47" fill="#efd391"/>
          <path d="M0 168Q85 81 213 153T480 114V240H0" fill="#608b73"/>
          <path d="M0 189Q122 110 245 180T480 152V240H0" fill="#42735e"/>
          <g fill="#f6f1dc">
            <path d="M66 210V123H178V210M296 210V123H414V210M166 210V91L240 53L314 91V210"/>
            <path d="M150 93L240 46L330 93" fill="none" stroke="#f6f1dc" stroke-width="5"/>
          </g>
          <g fill="#265545">
            <path d="M212 210V154a28 28 0 0 1 56 0V210"/>
            <circle cx="240" cy="88" r="13"/>
            <path v-for="x in [82,110,138,326,354,382]" :key="x" :d="`M${x} 142h16v19h-16z m0 31h16v19h-16z`"/>
            <path v-for="x in [178,280]" :key="x" :d="`M${x} 115h22v78h-22z`"/>
          </g>
          <path d="M240 79v9l6 4M50 210h380m-357 8h334m-310 8h286" stroke="#f6f1dc" stroke-width="3" fill="none"/>
        </svg>
      </div>
      <form class="credentials" @submit.prevent="login">
        <h2>{{ register ? '注册学生账号' : '登录校园账号' }}</h2>
        <label>{{ register ? '学号' : '账号' }}<input v-model="account" required autocomplete="username" placeholder="学号或工作人员账号"></label>
        <label>密码<input v-model="password" required type="password" :autocomplete="register ? 'new-password' : 'current-password'"  placeholder="请输入密码"></label>
        <label v-if="register">通知邮箱<input v-model.trim="email" required type="email" autocomplete="email"></label>
        <p v-if="notice" role="status">{{notice}}</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="primary" :disabled="busy">{{ busy ? '正在连接…' : register ? '注册' : '登录' }}</button>
        <button type="button" class="text-btn" :disabled="busy" @click="register=!register; password=error=notice=''">{{register?'返回登录':'注册学生账号'}}</button>
      </form>
    </div>
</template>
<style scoped>
.login { margin:clamp(28px,8vh,88px) auto; max-width:910px; display:grid; grid-template-columns:1fr 1fr; overflow:hidden; box-shadow:0 16px 48px #20362f0c }
.intro { position:relative; padding:46px 10% 220px; background:#204d40; color:#fff; overflow:hidden }
.intro p { color:#cdded0; font-size:14px; letter-spacing:.12em }
.intro svg { position:absolute; bottom:0; left:0; width:100% }
h1 { margin:0; font:600 clamp(30px,4vw,42px)/1.4 'Songti SC',serif; letter-spacing:.06em }
.intro h1 { margin:20px 0 8px }
.credentials { display:grid; align-content:center; gap:20px; padding:clamp(24px,5vw,58px); min-width:0 }
.credentials h2,.credentials p { margin:0 }
.credentials label { font-size:15px; font-weight:600; min-width:0 }
.credentials input { font-size:16px; font-weight:400 }
@media(max-width:720px) {
  .login { margin:28px auto; grid-template-columns:minmax(0,1fr) }
  .intro { padding:20px 24px 24px }
  .intro p { margin:0 }
  .intro h1 { margin:8px 0 0 }
  .intro span { display:none }
  .intro svg { width:min(42%,190px); left:auto; right:0 }
}
</style>
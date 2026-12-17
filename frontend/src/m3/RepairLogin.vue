<script setup lang="ts">
defineProps<{ busy: boolean; error: string }>()
defineEmits<{ login: [] }>()
const account = defineModel<string>('account', { required: true })
const password = defineModel<string>('password', { required: true })
</script>

<template>
  <section class="login panel" aria-labelledby="repair-login">
    <div class="intro">
      <p>校园服务　/　物业维修</p>
      <h1 id="repair-login">教室报修</h1>
      <span>提交教室故障，跟进维修和验收进度。</span>
      <svg viewBox="0 0 480 240" aria-hidden="true">
        <circle cx="358" cy="73" r="46" fill="#efd391" />
        <path d="M0 149Q92 68 209 148T480 110V240H0" fill="#608b73" />
        <path d="M0 188Q104 106 230 176T480 151V240H0" fill="#42735e" />
        <g fill="#f6f1dc">
          <path d="M68 211V103H310V211M300 121H415V211H300Z" />
          <path d="M58 95H321V103H58ZM104 95V77H168V95Z" />
        </g>
        <g fill="#265545">
          <path v-for="x in [86,122,158,194,230,266,330,366]" :key="x"
            :d="`M${x} 135h23v23h-23z m0 36h23v23h-23z`" />
          <path d="M86 113H290V121H86Z" />
        </g>
        <g stroke="#204d40" stroke-width="5" stroke-linejoin="round">
          <path d="M214 164V148Q214 141 221 141H259Q266 141 266 148V164" fill="none" />
          <rect x="166" y="155" width="148" height="56" rx="7" fill="#efd391" />
          <path d="M166 178H314" fill="none" />
          <path d="M229 170H251V188H229Z" fill="#f6f1dc" />
        </g>
        <path d="M50 212H430M72 220H408M97 228H383" stroke="#f6f1dc" stroke-width="3" />
      </svg>
    </div>
    <form class="credentials" @submit.prevent="$emit('login')">
      <h2>登录校园账号</h2>
      <label>账号<input v-model="account" :disabled="busy" required autocomplete="username" placeholder="学号或工作人员账号" /></label>
      <label>密码<input v-model="password" :disabled="busy" required type="password" autocomplete="current-password" placeholder="请输入密码" /></label>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button class="primary" :disabled="busy">{{ busy ? '正在连接…' : '登录' }}</button>
      <small>学生和维修工作人员共用此入口。</small>
    </form>
  </section>
</template>

<style scoped>
.login {
  margin: clamp(28px, 8vh, 88px) auto;
  max-width: 910px;
  display: grid;
  grid-template-columns: 1fr 1fr;
  overflow: hidden;
  box-shadow: 0 16px 48px #20362f0c;
}
.intro {
  position: relative;
  padding: 46px 10% 220px;
  background: #204d40;
  color: white;
}
.intro p { color: #cdded0; font-size: 14px; letter-spacing: .12em }
.intro svg { position: absolute; bottom: 0; left: 0; width: 100% }
h1 { margin: 20px 0 8px; font: 600 clamp(30px, 4vw, 42px)/1.4 'Songti SC', serif; letter-spacing: .06em }
.credentials { display: grid; align-content: center; gap: 20px; padding: clamp(24px, 5vw, 58px); min-width: 0 }
.credentials h2, .credentials p { margin: 0 }
.credentials label { font-size: 15px; font-weight: 600; min-width: 0 }
.credentials input { font-size: 16px; font-weight: 400 }
@media (max-width: 720px) {
  .login { margin: 28px auto; grid-template-columns: minmax(0, 1fr) }
  .intro { padding: 20px 24px 24px }
  .intro p { margin: 0 }
  .intro h1 { margin: 8px 0 0 }
  .intro span { display: none }
  .intro svg { width: min(40%, 190px); left: auto; right: 0 }
}
@media (max-width: 360px) {
  .intro svg { width: 32% }
}
</style>

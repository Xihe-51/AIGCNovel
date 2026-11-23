import request from '@/utils/request';

// 定义登录函数
export const login = async (username: string, password: string): Promise<void> => {
  const response = await request.post('/user/login', {
    username,
    password
  });

  // 登录成功后，保存 token
  const { access_token } = response.data;
  localStorage.setItem('token', access_token);
};

// 定义注册接口
export const register = async (
  email: string,
  password: string,
  username: string,
  phone?: string // phone 是可选参数
): Promise<void> => {
  await request.post('/user/register', {
    email,
    password,
    username,
    phone
  });
};

// 发送找回密码验证码
export const forgotPassword = async (email: string): Promise<any> => {
  const response = await request.post('/user/forgot_password', { email });
  return response.data;
};

// 用邮箱 + 验证码重置密码
export const resetPassword = async (
  email: string,
  code: string,
  newPassword: string
): Promise<any> => {
  const response = await request.post('/user/reset_password', {
    email,
    code,
    new_password: newPassword,
  });
  return response.data;
};
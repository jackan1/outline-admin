import { useState } from "react";
import { Button, Card, Form, Input, Typography, message } from "antd";
import { useNavigate } from "react-router-dom";
import { authApi } from "@/api/auth";
import { useAuth } from "@/store/auth";

export function LoginPage() {
  const [loading, setLoading] = useState(false);
  const setToken = useAuth((s) => s.setToken);
  const nav = useNavigate();

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        background: "#f0f2f5",
        padding: 24,
      }}
    >
      <Card title="Outline 密钥管理" style={{ width: "100%", maxWidth: 400 }}>
        <Typography.Paragraph type="secondary">
          输入管理密码
        </Typography.Paragraph>
        <Form
          layout="vertical"
          onFinish={async (v: { password: string }) => {
            setLoading(true);
            try {
              const r = await authApi.login(v.password);
              setToken(r.access_token);
              nav("/");
            } catch (e: unknown) {
              const err = e as { response?: { data?: { detail?: string } } };
              message.error(err.response?.data?.detail ?? "登录失败");
            } finally {
              setLoading(false);
            }
          }}
        >
          <Form.Item name="password" label="密码" rules={[{ required: true }]}>
            <Input.Password autoFocus />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={loading} block>
            登录
          </Button>
        </Form>
      </Card>
    </div>
  );
}

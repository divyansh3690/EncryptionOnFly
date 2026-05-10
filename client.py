import requests
import json
class EConFly:
    
    
    def __init__(self, vault_addr,vault_token):
        self.VAULT_ADDR=vault_addr
        self.VAULT_TOKEN=vault_token    
        self.MASTER_KEY=None
    def verify_connection(self ):#made it as a lazy validation, and didnt put it in constructors.
        try:
            address=self.VAULT_ADDR
            token=self.VAULT_TOKEN
            url_server=address+"/v1"+"/auth/token/lookup-self"
            response=requests.get(url=url_server,headers={"X-Vault-Token": token})
            # print(response.request.body)
            return response.status_code,response
        except Exception as e:
            return {"Error":e}
        
    
    def create_key(self,key_name): # Master key initialization
        try:
            address=self.VAULT_ADDR
            token=self.VAULT_TOKEN
            if not key_name:
                return {"Error":"key_name is required"}
            # key_name_attr=f"/{key_name}" if key_name else ""
            url_endpoint=address+"/v1"+f"/transit/keys/{key_name}"
            payload={ # this is set to RSA for v1, need to onboard in coming versions
                "type":"rsa-2048"
            }
            response=requests.post(url_endpoint,json=payload,headers={"X-Vault-Token":token})
            # body=response.json()
            print(response.text,response.status_code)
            if response.status_code==200 or response.status_code==201 or response.status_code==204:
                self.MASTER_KEY=key_name
                return True

            else:
                return False
        
        except Exception as e:
            return {"Error":e}
    
    def sign_key(self,key):
        response_status,response=self.verify_connection()
        if response_status!=200:
            return {"Error":f"Vault unavailable {response,response_status}"}
        if not key:
            return {"Error":f"key required"}
        
        address=self.VAULT_ADDR
        token=self.VAULT_TOKEN     
        json_data={
            "plaintext": key
        }   
        url_endpoint=address+"/v1"+f"/transit/encrypt/{self.MASTER_KEY}"
        key_response=requests.post(url=url_endpoint,json=json_data,headers={"X-Vault-Token":token})
        
        
        endpoint_response=key_response.json()
        endpoint_data=endpoint_response.get("data","").get("ciphertext","")
        return endpoint_data,key_response.status_code
    # def encrypt_data(self, data):


import secrets
api_key = secrets.token_hex(32)

 
# print(test_key,"is here")
obj=EConFly("http://192.168.1.132:8200","")
print(obj)
print(obj.verify_connection())
print(obj.create_key("Certsecure")) # 
print(obj.sign_key(key=api_key))